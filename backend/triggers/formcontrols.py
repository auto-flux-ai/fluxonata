"""Custom controls: a field of a form made of other fields.

A control is described by a *spec* (`formbuilder.Control`, published in versions) and a form field of type `custom` keeps a copy of the
spec it uses, so a form is self-contained: it is validated, published, exported and served without looking anything up.

    mode "group"   one set of sub-fields; the value is an object                     (an address, a person, a date range…)
    mode "repeat"  the same set of sub-fields repeated; the value is a list of objects (invoice lines, guests…)
    mode "items"   a list of boxes to tick, each opening optional details; the value is a list (of the chosen values, or
                   of objects `{value, …details}` when the control has details)
    mode "choice"  one choice among a list (a drop-down or radio buttons), each option possibly opening its own details; the
                   value is the chosen value, or an object `{value, …details}` when there are details

Details of a choice are the control's shared `parts` followed by the `parts` of the option itself, so an option may bring a list
of boxes, another drop-down or a whole nested control. A control never carries a call to a web service (it is reused by many forms, which each have their own): it may only declare
`dynamic` (its options are supplied by the form that uses it), and the FORM FIELD then holds the reading of the service: `source`
(the options) and, for any control, `prefill` (the whole value), both through a connection of the workspace, never from the browser.
Options may be put in `group`s (a heading above consecutive options) and `disabled` (shown, not selectable); a list of boxes or a
choice may be shown as a searchable drop-down (`display: "dropdown"`). A repeated control may be shown as a table (`display: "table"`, one column
per sub-field, a drop-down per line…) with totals under chosen numeric columns. Controls nest up to MAX_DEPTH levels.

The sub-fields (`parts`) are ordinary form fields laid out on the 12-column grid, with their own required/min/max, options,
conditional rules and calculated values: one line of a control is validated *as a small form* by `formengine`, so everything
a form field can do, a part can do (nested controls excepted).
"""

import re

from . import shaping

MODES = ("group", "repeat", "items", "choice")
PART_TYPES = {"text", "textarea", "number", "email", "date", "select", "radio", "checkbox", "checkbox_list", "custom"}
BLOCK_PARTS = {"heading", "paragraph", "divider", "group"}
MAX_PARTS, MAX_ROWS, MAX_ITEMS, MAX_DEPTH = 30, 50, 100, 3
MAX_SLOTS = 10  # named places where the FORM plugs a reading of a service (one connection each) into the sub-fields of a control
SLOT_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
SLOT_PARTS = {
    "select",
    "radio",
    "combobox",
}  # the sub-fields that may take their options from a slot (`options_from`): one value each
SLOT_KINDS = ("list", "value")  # a slot offers a list of choices (default) or one single value
VALUE_PARTS = {
    "text",
    "textarea",
    "number",
    "email",
    "date",
}  # the sub-fields that may take their value from a slot (`value_from`)
BOUND_TYPES = {
    "text",
    "textarea",
    "number",
    "email",
    "date",
    "select",
    "radio",
    "combobox",
}  # form fields a slot may read the value of
MAX_TITLE = 60  # the title of a column of a dual list
SPEC_KEYS = {
    "version",
    "mode",
    "parts",
    "items",
    "items_editable",
    "min",
    "max",
    "row_label",
    "add_label",
    "display",
    "totals",
    "placeholder",
    "dynamic",
    "slots",
    "available_label",
    "chosen_label",
}
ITEM_KEYS = {"value", "label", "parts", "group", "disabled"}
SOURCE_KEYS = (
    {
        "connection",
        "path",
        "items_path",
        "label_path",
        "value_path",
        "group_path",
        "disabled_path",
        "params",
    }
    | shaping.SHAPING_KEYS
    | shaping.CONNECTION_KEYS
)
PREFILL_KEYS = {"connection", "path", "value_path", "params"}
DISPLAYS = {
    "repeat": ("cards", "table"),
    "choice": ("select", "radio", "dropdown"),
    "items": ("list", "dropdown", "dual"),
}
CONTROL_KEYS = {"ref", "version", "name", "icon", "spec"}
REF_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,49}$")
ICON_RE = re.compile(r"^[A-Za-z0-9_]{1,40}$")
VERSION_RE = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")


_PLACEHOLDER = {"connection": "-", "path": "/"}  # stands for the reading the form plugs into a slot of a nested control


def _plain(part):
    """What the engine validates for a sub-field that depends on a slot. A sub-field that takes its options from a slot has none of its
    own: for the engine it is a text, and the values the slot really offered are checked apart (`slot_picks`). A nested control whose
    slots are plugged into those of its parent (`slot_map`) is read like a form field that has its readings: the parent's slots carry
    the real ones, the engine only needs to know that every slot of the nested control is filled."""
    if not isinstance(part, dict):
        return part
    if "default_from" in part:  # a slot name, not a field of the row: the engine only needs the rest
        return _plain({k: v for k, v in part.items() if k != "default_from"})
    if "options_from" in part:
        return {**{k: v for k, v in part.items() if k not in ("options_from", "options")}, "type": "text"}
    if "value_from" in part:
        return {k: v for k, v in part.items() if k != "value_from"}
    if "slot_map" in part:
        rest = {k: v for k, v in part.items() if k != "slot_map"}
        nested = (part.get("control") or {}).get("spec") if isinstance(part.get("control"), dict) else None
        slots = nested.get("slots") if isinstance(nested, dict) else None
        if isinstance(part["slot_map"], dict) and isinstance(slots, dict):
            rest["sources"] = {n: dict(_PLACEHOLDER) for n in slots}
        return rest
    return part


def row_definition(parts: list) -> dict:
    """The parts of one line, as the small form the engine validates."""
    return {"version": 1, "sections": [{"id": "row", "title": "Ligne", "fields": [_plain(p) for p in parts]}]}


def slot_keys(spec) -> dict[str, str]:
    """{key of a sub-field: slot it takes its options from} over the shared sub-fields and those of the options."""
    if not isinstance(spec, dict):
        return {}
    subs = [*spec.get("parts", []), *(p for o in spec.get("items", []) for p in (o or {}).get("parts", []))]
    return {p["key"]: p["options_from"] for p in subs if isinstance(p, dict) and isinstance(p.get("options_from"), str)}


def _subs(spec) -> list[dict]:
    """Every sub-field of a control: the shared ones and those the options open."""
    if not isinstance(spec, dict):
        return []
    subs = [*spec.get("parts", []), *(p for o in spec.get("items", []) for p in (o or {}).get("parts", []))]
    return [p for p in subs if isinstance(p, dict)]


def _nested(spec) -> list[dict]:
    """The nested controls that take their slots from this control (`slot_map`)."""
    return [p for p in _subs(spec) if isinstance(p.get("control"), dict) and isinstance(p.get("slot_map"), dict)]


def slot_kind(spec, name: str) -> str:
    """What a slot of a control offers: a `list` of choices (default) or one `value`."""
    slots = spec.get("slots") if isinstance(spec, dict) else None
    entry = slots.get(name) if isinstance(slots, dict) else None
    return entry.get("kind", "list") if isinstance(entry, dict) else "list"


def _cells(field: dict, value, route=None):
    """(what, slot, value) of every sub-field of a control value plugged into a slot, at any depth of nested controls: `what` is
    "options" (`options_from`) or "value" (`value_from`). `route` turns a slot of a nested control into the slot of the form field."""
    spec = (field.get("control") or {}).get("spec")
    nested = _nested(spec)
    subs = _subs(spec)
    if not nested and not any("options_from" in p or "value_from" in p for p in subs):
        return
    at = route or (lambda n: n)
    for row in value if isinstance(value, list) else [value]:
        if not isinstance(row, dict):
            continue
        for p in subs:
            for what, name in (("options", p.get("options_from")), ("value", p.get("value_from"))):
                if isinstance(name, str) and row.get(p.get("key")) not in (None, ""):
                    yield what, at(name), row[p["key"]]
        for n in nested:
            if row.get(n.get("key")) not in (None, ""):
                yield from _cells(n, row[n["key"]], _compose(n["slot_map"], route))


def slot_picks(field: dict, value) -> list[tuple[str, str]]:
    """(slot, value) of what must have been offered by a service: the choices of every sub-field that takes its options from a slot,
    and the value of a sub-field the form locked on a service's answer (`locked`)."""
    sources = field.get("sources") or {}
    out = []
    for what, slot, v in _cells(field, value):
        bound = sources.get(slot)
        if what == "options" or (isinstance(bound, dict) and bound.get("locked") and "field" not in bound):
            out.append((slot, str(v)))
    return out


def bound_fields(field: dict) -> dict[str, str]:
    """{slot: key of the form field} for every slot of a control field that reads the value of another field of the form."""
    sources = field.get("sources")
    if not isinstance(sources, dict):
        return {}
    return {s: b["field"] for s, b in sources.items() if isinstance(b, dict) and isinstance(b.get("field"), str)}


def linked_problem(field: dict, value, values: dict) -> str:
    """A sub-field the form locked on another field (`locked`) keeps that field's value: the server checks it, nothing is trusted
    from the browser."""
    sources = field.get("sources") or {}
    for what, slot, v in _cells(field, value):
        bound = sources.get(slot)
        if what != "value" or not isinstance(bound, dict) or not bound.get("locked") or "field" not in bound:
            continue
        other = values.get(bound["field"])
        want = str(other) if isinstance(other, (str, int, float)) and not isinstance(other, bool) else ""
        if str(v) != want:
            return f"Cette valeur est reprise du champ « {bound['field']} » : elle ne peut pas être modifiée."
    return ""


def _compose(slot_map: dict, route):
    """A slot of the nested control -> its slot in the parent -> (through `route`) the slot of the form field."""
    return lambda name: (route or (lambda n: n))(slot_map.get(name, name))


def plugged_parts(spec, slot: str) -> list[dict]:
    """The sub-fields plugged into a slot, at any depth: directly (`options_from`) or through a nested control (`slot_map`)."""
    out = [p for p in _subs(spec) if slot in (p.get("options_from"), p.get("value_from"), p.get("default_from"))]
    for n in _nested(spec):
        for child, parent in n["slot_map"].items():
            if parent == slot:
                out += plugged_parts(n["control"].get("spec"), child)
    return out


def control_picks(field: dict, value) -> list[str]:
    """The values a control value picks among the options of the form field's own `source` (the fixed ones of the control apart)."""
    spec = field["control"]["spec"]
    if spec.get("mode") not in ("items", "choice") or not isinstance(field.get("source"), dict):
        return []
    fixed = {o["value"] for o in items_of(field)}
    picked = value if isinstance(value, list) else [value]
    raw = [p.get("value") if isinstance(p, dict) else p for p in picked]
    return [str(v) for v in raw if v not in (None, "") and v not in fixed]


def has_details(spec: dict) -> bool:
    """Whether a choice or a box opens details: shared sub-fields, or sub-fields of one of the options."""
    sub = [*spec.get("parts", []), *(p for o in spec.get("items", []) for p in o.get("parts", []))]
    return any(p.get("type") not in BLOCK_PARTS for p in sub)


def produces(spec: dict) -> str:
    """The JSON type the control hands to the workflow."""
    mode = spec.get("mode")
    if mode == "choice":
        return "object" if has_details(spec) else "string"
    return "object" if mode == "group" else "array"


def depth(spec, limit: int = MAX_DEPTH + 2) -> int:
    """Levels of controls below (and including) this spec; stops counting past `limit`."""
    if not isinstance(spec, dict) or limit <= 0:
        return 0
    subs = list(spec.get("parts", [])) if isinstance(spec.get("parts"), list) else []
    if isinstance(spec.get("items"), list):
        subs += [
            p for o in spec["items"] if isinstance(o, dict) and isinstance(o.get("parts"), list) for p in o["parts"]
        ]
    below = [
        depth(p["control"].get("spec"), limit - 1)
        for p in subs
        if isinstance(p, dict) and isinstance(p.get("control"), dict)
    ]
    return 1 + max(below, default=0)


def _short(text, limit: int) -> bool:
    return isinstance(text, str) and len(text) <= limit


def _check_parts(parts, mode: str, path: str, *, key_reserved: bool) -> dict[str, str]:
    """Each sub-field is an ordinary field of a simple type, or a nested control (never a dynamic list or a table)."""
    out: dict[str, str] = {}
    if not isinstance(parts, list) or len(parts) > MAX_PARTS:
        return {path: f"{MAX_PARTS} sous-champs au plus."}
    for i, part in enumerate(parts):
        kind = part.get("type") if isinstance(part, dict) else None
        if not isinstance(part, dict) or (
            kind not in PART_TYPES and kind not in BLOCK_PARTS and not (kind == "combobox" and "options_from" in part)
        ):
            out[f"{path}.{i}"] = "Type de sous-champ non permis (pas de liste dynamique ni de tableau)."
        elif "source" in part or "prefill" in part or "sources" in part:
            out[f"{path}.{i}"] = (
                "Un sous-champ ne lit pas de service : seul le champ de premier niveau du formulaire le peut "
                "(un sous-champ se relie à un emplacement du contrôle avec « options_from »)."
            )
        elif (
            isinstance(part.get("control"), dict)
            and isinstance(part["control"].get("spec"), dict)
            and part["control"]["spec"].get("slots")
            and not isinstance(part.get("slot_map"), dict)
        ):
            out[f"{path}.{i}.slot_map"] = (
                "Ce contrôle imbriqué a des emplacements : reliez chacun à un emplacement de ce contrôle (« slot_map »)."
            )
        elif key_reserved and part.get("key") == "value":
            out[f"{path}.{i}.key"] = "« value » est réservé au choix de la liste."
    return out


def _check_service(cfg, keys: set, path: str) -> dict[str, str]:
    """A reading of a web service: a connection, a path (placeholders = fields of the form) and where to read in the reply."""
    if not isinstance(cfg, dict) or set(cfg) - keys:
        return {path: "Lecture d'un service invalide."}
    for name in sorted(keys - {"params", "connections"}):
        if not _short(cfg.get(name, ""), 300):
            return {f"{path}.{name}": "Texte de 300 caractères au plus."}
    if not (cfg.get("connection") or cfg.get("connection_from")) or not str(cfg.get("path", "")).startswith("/"):
        return {path: "Indiquez la connexion et un chemin qui commence par « / »."}
    params = cfg.get("params", [])
    if not isinstance(params, list) or len(params) > 5 or not all(_short(p, 64) and p for p in params):
        return {f"{path}.params": "Cinq paramètres au plus (noms de champs du formulaire)."}
    return shaping.check(cfg, path) if "items_path" in keys else {}


def _item_parts_problem(o: dict, at: str, shared: list, editable, mode: str) -> dict[str, str]:
    """The sub-fields an option opens: allowed, valid, keys not already used by the shared ones."""
    from . import formengine

    if editable:
        return {at: "Une liste que le concepteur du formulaire modifie n'a pas de détails propres à chaque choix."}
    bad = _check_parts(o["parts"], mode, at, key_reserved=True)
    if bad:
        return bad
    keys = [p.get("key") for p in [*shared, *o["parts"]]]
    if len(set(keys)) != len(keys):
        return {at: "Une clé est déjà utilisée par les sous-champs communs."}
    for key, message in formengine.check_definition(row_definition([*shared, *o["parts"]])).items():
        m = re.match(r"^sections\.0\.fields\.(\d+)(.*)$", key)
        if m and int(m.group(1)) >= len(shared):
            bad[f"{at}.{int(m.group(1)) - len(shared)}{m.group(2)}"] = message
    return bad


def _check_item(o: dict, at: str, shared: list, editable, mode: str) -> dict[str, str]:
    """One option: known keys, group and disabled flag, then its own sub-fields."""
    if set(o) - ITEM_KEYS:
        return {at: "Option invalide (valeur, libellé, groupe, désactivée et sous-champs)."}
    if not _short(o.get("group", ""), 120) or not isinstance(o.get("disabled", False), bool):
        return {at: "Groupe de 120 caractères au plus ; « désactivée » : vrai ou faux."}
    if "parts" not in o:
        return {}
    return _item_parts_problem(o, f"{at}.parts", shared, editable, mode)


def _check_items(spec: dict, mode: str, path: str, draft: bool) -> dict[str, str]:
    """The boxes or the options of a list: value, label and, facultatively, the sub-fields this option opens."""
    from . import formengine

    items = spec.get("items", [])
    if not isinstance(items, list):
        return {f"{path}.items": "Une liste de choix est attendue."}
    if len(items) > MAX_ITEMS:
        return {f"{path}.items": f"{MAX_ITEMS} choix au plus."}
    out: dict[str, str] = {}
    editable = spec.get("items_editable")
    if "items_editable" in spec and (mode != "items" or not isinstance(editable, bool)):
        out[f"{path}.items_editable"] = "Vrai ou faux attendu (liste à cocher seulement)."
    plain = [{k: v for k, v in o.items() if k in ("value", "label")} if isinstance(o, dict) else o for o in items]
    if items or not (editable or draft or spec.get("dynamic")):
        out.update(formengine._check_choices({"options": plain}, f"{path}.items"))
    if out:
        return out
    shared = spec.get("parts", [])
    for i, o in enumerate(items):
        bad = _check_item(o, f"{path}.items.{i}", shared, editable, mode)
        if bad:
            return bad
    return out


def _check_spec_display(spec: dict, mode: str, path: str) -> dict[str, str]:
    """Dynamic options, display, column titles and placeholder."""
    out: dict[str, str] = {}
    if "dynamic" in spec and (
        not isinstance(spec["dynamic"], bool) or mode not in ("items", "choice") or spec.get("items_editable")
    ):
        out[f"{path}.dynamic"] = (
            "Options fournies par le formulaire : liste à cocher ou choix, dont la liste n'est pas modifiable."
        )
    if "display" in spec and spec["display"] not in DISPLAYS.get(mode, ()):
        out[f"{path}.display"] = "Affichage non proposé pour ce type de contrôle."
    elif spec.get("display") == "dual" and has_details(spec):
        out[f"{path}.display"] = (
            "La liste double ne porte pas de détails par option : retirez les sous-champs ou choisissez un autre affichage."
        )
    for name in ("available_label", "chosen_label"):
        if name in spec and (
            mode != "items"
            or spec.get("display") != "dual"
            or not _short(spec[name], MAX_TITLE)
            or not spec[name].strip()
        ):
            out[f"{path}.{name}"] = (
                f"Titre de colonne de {MAX_TITLE} caractères au plus, pour la liste double seulement."
            )
    if "placeholder" in spec and (mode not in ("items", "choice") or not _short(spec["placeholder"], 120)):
        out[f"{path}.placeholder"] = "Texte d'invite de 120 caractères au plus (liste à cocher et choix)."
    return out


def _check_slots(spec: dict, path: str) -> dict[str, str]:
    """The slots a control declares (named places the FORM fills with a reading of a service) and the sub-fields plugged into them."""
    slots = spec.get("slots", {})
    out: dict[str, str] = {}
    if "slots" in spec and (
        not isinstance(slots, dict)
        or len(slots) > MAX_SLOTS
        or not all(
            isinstance(k, str)
            and SLOT_RE.match(k)
            and isinstance(v, dict)
            and not set(v) - {"label", "kind"}
            and _short(v.get("label", ""), 120)
            and v.get("kind", "list") in SLOT_KINDS
            for k, v in slots.items()
        )
    ):
        return {
            f"{path}.slots": f"{MAX_SLOTS} emplacements au plus : nom en minuscules (lettres, chiffres, _), libellé de 120 caractères au plus, type « list » ou « value »."
        }
    out.update(_check_slot_maps(spec, slots, path))
    holders = [("parts", spec.get("parts", []))]
    holders += [(f"items.{i}.parts", o.get("parts", [])) for i, o in enumerate(spec.get("items", []))]
    for where, parts in holders:
        for i, part in enumerate(parts):
            out.update(_check_plug(part, slots, f"{path}.{where}.{i}"))
    return out


def _check_default_plug(part: dict, slots: dict) -> str:
    """`default_from`: a drop-down list whose first choice is the value a slot offers."""
    slot = part["default_from"]
    if part.get("type") not in SLOT_PARTS or "value_from" in part:
        return "« default_from » : liste déroulante, boutons radio ou liste avec recherche."
    if slot not in slots:
        return f"Emplacement « {slot} » non déclaré dans les emplacements du contrôle."
    if slots[slot].get("kind", "list") != "value":
        return f"L'emplacement « {slot} » donne une liste, pas une valeur : une valeur par défaut est une seule valeur."
    return ""


def _check_options_plug(part: dict, slots: dict) -> str:
    if "options_from" not in part:
        return ""
    if part.get("type") not in SLOT_PARTS or "options" in part:
        return "« options_from » : liste déroulante, boutons radio ou liste avec recherche, sans options propres."
    if part["options_from"] not in slots:
        return f"Emplacement « {part['options_from']} » non déclaré dans les emplacements du contrôle."
    if slots[part["options_from"]].get("kind", "list") != "list":
        return f"L'emplacement « {part['options_from']} » donne une valeur, pas une liste : utilisez « value_from »."
    return ""


def _check_value_plug(part: dict, slots: dict) -> str:
    if "value_from" not in part:
        return ""
    if part.get("type") not in VALUE_PARTS or "compute" in part:
        return "« value_from » : champ texte, texte long, nombre, e-mail ou date, sans calcul."
    if part["value_from"] not in slots:
        return f"Emplacement « {part['value_from']} » non déclaré dans les emplacements du contrôle."
    if slots[part["value_from"]].get("kind", "list") != "value":
        return f"L'emplacement « {part['value_from']} » donne une liste, pas une valeur : utilisez « options_from »."
    return ""


def _check_plug(part: dict, slots: dict, at: str) -> dict[str, str]:
    """A sub-field takes its options (`options_from`) from a slot that offers a list, or its value (`value_from`) from a slot that offers one value."""
    if "options_from" in part and "value_from" in part:
        return {at: "Un sous-champ prend ses options OU sa valeur d'un emplacement, pas les deux."}
    if "default_from" in part and (problem := _check_default_plug(part, slots)):
        return {at: problem}
    if problem := _check_options_plug(part, slots) or _check_value_plug(part, slots):
        return {at: problem}
    return {}


SIBLING = "@"  # in a `slot_map`, « @key » is the sub-field `key` next to the nested control: its value feeds the slot (never a slot name)


def _link_problem(link: dict, part: dict, parts: list, slots: dict, inner: dict) -> str:
    """Why the targets of a `slot_map` are wrong ("" when they are fine): a slot of this control of the same kind, or (for a slot that offers
    a value) a sub-field next to the nested control, `@key`."""
    siblings = {p.get("key"): p for p in parts if isinstance(p, dict) and p is not part}
    for child, target in link.items():
        if not isinstance(target, str):
            return (
                "Chaque emplacement du contrôle imbriqué se relie à un emplacement déclaré par ce contrôle (« slots »)."
            )
        if target.startswith(SIBLING):
            sibling = siblings.get(target[1:])
            if slot_kind(inner, child) != "value":
                return "Seul un emplacement « valeur » peut reprendre un sous-champ voisin."
            if sibling is None or sibling.get("type") not in BOUND_TYPES:
                return f"« {target[1:]} » n'est pas un sous-champ voisin dont la valeur peut être reprise (texte, nombre, date, liste…)."
        elif target not in slots:
            return (
                "Chaque emplacement du contrôle imbriqué se relie à un emplacement déclaré par ce contrôle (« slots »)."
            )
        elif slot_kind(inner, child) != slots[target].get("kind", "list"):
            return "Un emplacement « liste » se relie à une liste, un emplacement « valeur » à une valeur."
    return ""


def _check_slot_maps(spec: dict, slots, path: str) -> dict[str, str]:
    """A nested control plugs each of its slots into a slot of this control, which the form then fills (one reading per slot)."""
    out: dict[str, str] = {}
    for where, parts in [
        ("parts", spec.get("parts", [])),
        *((f"items.{i}.parts", o.get("parts", [])) for i, o in enumerate(spec.get("items", []))),
    ]:
        for i, part in enumerate(parts):
            if not isinstance(part, dict) or "slot_map" not in part:
                continue
            at = f"{path}.{where}.{i}.slot_map"
            ctl = part.get("control")
            inner = ctl.get("spec") if isinstance(ctl, dict) else None
            wanted = (
                set(inner.get("slots", {}))
                if isinstance(inner, dict) and isinstance(inner.get("slots"), dict)
                else set()
            )
            link = part["slot_map"]
            if not isinstance(link, dict) or not wanted:
                out[at] = (
                    "« slot_map » : seulement pour un contrôle imbriqué qui a des emplacements, sous forme {emplacement du contrôle imbriqué: emplacement de ce contrôle}."
                )
            elif set(link) != wanted:
                out[at] = (
                    f"Reliez chacun des emplacements du contrôle imbriqué ({', '.join(sorted(wanted))}) à un emplacement de ce contrôle."
                )
            elif problem := _link_problem(link, part, parts, slots, inner if isinstance(inner, dict) else {}):
                out[at] = problem
    return out


def _check_spec_totals(spec: dict, mode: str, path: str, data: list) -> dict[str, str]:
    """Totals of a table of repeated rows: numeric columns, each once."""
    out: dict[str, str] = {}
    if "totals" in spec:
        numeric = {p["key"] for p in data if p.get("type") == "number"}
        totals = spec["totals"]
        if (
            mode != "repeat"
            or spec.get("display") != "table"
            or not isinstance(totals, list)
            or not all(isinstance(k, str) and k in numeric for k in totals)
            or len(set(totals)) != len(totals)
        ):
            out[f"{path}.totals"] = "Totaux : colonnes numériques d'un tableau de lignes répétées."
    return out


def _check_spec_bounds(spec: dict, mode: str, path: str) -> dict[str, str]:
    """Minimum and maximum of a list or of repeated rows, and the labels of rows."""
    out: dict[str, str] = {}
    cap = MAX_ROWS if mode == "repeat" else MAX_ITEMS
    if mode in ("group", "choice"):
        if "min" in spec or "max" in spec:
            out[f"{path}.min"] = "Ce contrôle n'a ni minimum ni maximum."
    else:
        lo, hi = spec.get("min", 0), spec.get("max", cap)
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (lo, hi)) or not 0 <= lo <= hi <= cap:
            out[f"{path}.min"] = f"Minimum et maximum : entiers, 0 ≤ minimum ≤ maximum ≤ {cap}."
    for name in ("row_label", "add_label"):
        if name in spec and (mode != "repeat" or not _short(spec[name], 60)):
            out[f"{path}.{name}"] = "Texte de 60 caractères au plus (lignes répétées seulement)."
    for name in ("row_label", "add_label"):
        if name in spec and (mode != "repeat" or not _short(spec[name], 60)):
            out[f"{path}.{name}"] = "Texte de 60 caractères au plus (lignes répétées seulement)."
    return out


def _check_spec_parts(spec: dict, mode: str, path: str, draft: bool) -> dict[str, str]:
    """The sub-fields: well formed, at least one unless it is a draft, and valid as a form definition."""
    from . import formengine

    parts = spec.get("parts", [])
    out = _check_parts(parts, mode, f"{path}.parts", key_reserved=mode in ("items", "choice"))
    if out:
        return out
    data = [p for p in parts if p.get("type") not in BLOCK_PARTS]
    if mode not in ("items", "choice") and not data and not draft:
        return {f"{path}.parts": "Ajoutez au moins un sous-champ."}
    for key, message in formengine.check_definition(row_definition(parts)).items():
        m = re.match(r"^sections\.0\.fields\.(\d+)(.*)$", key)
        out[f"{path}.parts.{m.group(1)}{m.group(2)}" if m else path] = message
    return out


def refs_in(spec, limit: int = MAX_DEPTH + 2) -> set[str]:
    """Références des contrôles personnalisés utilisés (à tous les niveaux) dans les sous-champs de cette description."""
    if not isinstance(spec, dict) or limit <= 0:
        return set()
    subs = list(spec.get("parts", [])) if isinstance(spec.get("parts"), list) else []
    if isinstance(spec.get("items"), list):
        subs += [
            p for o in spec["items"] if isinstance(o, dict) and isinstance(o.get("parts"), list) for p in o["parts"]
        ]
    out: set[str] = set()
    for p in subs:
        c = p.get("control") if isinstance(p, dict) else None
        if isinstance(c, dict):
            if isinstance(c.get("ref"), str):
                out.add(c["ref"])
            out |= refs_in(c.get("spec"), limit - 1)
    return out


def check_spec(spec, path: str = "spec", *, draft: bool = False) -> dict[str, str]:
    """Structure of a control spec; {path: message}. A draft may still be empty (no sub-field yet): publishing is stricter."""
    if not isinstance(spec, dict) or set(spec) - SPEC_KEYS:
        return {path: "Contrôle invalide."}
    if spec.get("version") != 1:
        return {f"{path}.version": "Version de description : 1."}
    mode = spec.get("mode")
    if mode not in MODES:
        return {f"{path}.mode": "Mode : group, repeat, items ou choice."}
    if depth(spec) > MAX_DEPTH:
        return {path: f"Des contrôles imbriqués sur {MAX_DEPTH} niveaux au plus."}
    out = _check_spec_parts(spec, mode, path, draft)
    if out:
        return out
    if mode in ("items", "choice"):
        out.update(_check_items(spec, mode, path, draft))
        if out:
            return out
    elif "items" in spec or "items_editable" in spec:
        out[f"{path}.items"] = "Les choix ne concernent que la liste à cocher et le choix."
    data = [p for p in spec.get("parts", []) if p.get("type") not in BLOCK_PARTS]
    out.update(_check_spec_display(spec, mode, path))
    out.update(_check_slots(spec, path))
    if "totals" in spec:
        out.update(_check_spec_totals(spec, mode, path, data))
    out.update(_check_spec_bounds(spec, mode, path))
    return out


def check_field(field: dict, path: str) -> dict[str, str]:
    """The `control` of a form field of type custom: which control (and version) it is, and the spec copied from it."""
    c = field.get("control")
    if not isinstance(c, dict) or set(c) - CONTROL_KEYS or "spec" not in c:
        return {f"{path}.control": "Un contrôle personnalisé porte sa description (control.spec)."}
    if (
        not isinstance(c.get("ref"), str)
        or not REF_RE.match(c["ref"])
        or not VERSION_RE.match(str(c.get("version", "")))
    ):
        return {f"{path}.control": "Référence du contrôle (identifiant et version x.y.z) invalide."}
    icon = c.get("icon", "custom")
    if not _short(c.get("name", ""), 160) or not (isinstance(icon, str) and ICON_RE.match(icon)):
        return {f"{path}.control": "Nom (160 caractères au plus) ou icône invalide."}
    out = check_spec(c["spec"], f"{path}.control.spec")
    spec = c["spec"] if isinstance(c["spec"], dict) else {}
    if not out and "options" in field and not (spec.get("mode") == "items" and spec.get("items_editable")):
        out[f"{path}.options"] = "Ce contrôle n'a pas de choix modifiables."
    if not out and "source" in field:
        if not spec.get("dynamic"):
            out[f"{path}.source"] = "Ce contrôle ne reçoit pas ses options d'un service."
        else:
            out.update(_check_service(field["source"], SOURCE_KEYS, f"{path}.source"))
    if not out and "prefill" in field:
        out.update(_check_service(field["prefill"], PREFILL_KEYS, f"{path}.prefill"))
    if not out:
        out.update(_check_sources(field, spec, path))
    return out


def _search_problem(spec: dict, slot: str, path: str) -> dict[str, str]:
    """A reading that takes the typed text (`q`) feeds a search box: only a « liste avec recherche » (combobox) sub-field may be plugged
    into it (a drop-down or radio buttons never send what is typed, and would ask the service for an empty search)."""
    plugged = plugged_parts(spec, slot)
    if not plugged or any(p.get("type") != "combobox" for p in plugged):
        return {
            path: "Avec « q », l'emplacement ne se branche que sur des sous-champs « liste avec recherche » (combobox)."
        }
    return {}


def _check_sources(field: dict, spec: dict, path: str) -> dict[str, str]:
    """The readings of services the form plugs into the slots of its control: one per slot, each its own connection. The control
    carries none; a slot the form leaves empty is an error (nothing would be offered and nothing could be checked)."""
    slots = spec.get("slots", {})
    sources = field.get("sources")
    if "sources" in field and not isinstance(sources, dict):
        return {f"{path}.sources": "Une source par emplacement est attendue."}
    sources = sources or {}
    if not slots:
        return {f"{path}.sources": "Ce contrôle n'a pas d'emplacement de source."} if sources else {}
    out: dict[str, str] = {}
    for name in sources:
        if name not in slots:
            out[f"{path}.sources.{name}"] = "Emplacement inconnu : il n'est pas déclaré par le contrôle."
    for name in slots:
        cfg = sources.get(name)
        if cfg is None:
            out[f"{path}.sources.{name}"] = "Emplacement non relié à une source de données."
            continue
        out.update(_check_binding(field, spec, name, cfg, f"{path}.sources.{name}"))
    return out


def _check_binding(field: dict, spec: dict, name: str, cfg, path: str) -> dict[str, str]:
    """What fills one slot: a reading of a service, or (a slot that offers a value) another field of the form. `locked` : the
    sub-fields plugged into a slot that offers a value cannot be edited (the server checks it), for a value only."""
    value_slot = slot_kind(spec, name) == "value"
    if not isinstance(cfg, dict):
        return {path: "Lecture d'un service invalide."}
    if "locked" in cfg and (not value_slot or not isinstance(cfg["locked"], bool)):
        return {f"{path}.locked": "« locked » (vrai ou faux) : seulement pour un emplacement qui donne une valeur."}
    if "field" in cfg:
        other = cfg["field"]
        if not value_slot:
            return {path: "Un champ du formulaire ne peut alimenter qu'un emplacement qui donne une valeur."}
        if set(cfg) - {"field", "locked"} or not isinstance(other, str) or not other or not _short(other, 64):
            return {f"{path}.field": "Indiquez la clé d'un champ du formulaire."}
        if other == field.get("key"):
            return {f"{path}.field": "Un champ ne peut pas se lire lui-même."}
        return {}
    found = _check_service({k: v for k, v in cfg.items() if k != "locked"}, SOURCE_KEYS, path)
    if not found and "q" in cfg.get("params", []):
        found = _search_problem(spec, name, f"{path}.params")
    return found


def items_of(field: dict) -> list[dict]:
    """The boxes of an « items » control: the field's own list when the control lets the form author edit it."""
    spec = field["control"]["spec"]
    return field["options"] if spec.get("items_editable") and "options" in field else spec.get("items", [])


def _row(rdef: dict, labels: dict, value, prefix: str) -> tuple[dict | None, str]:
    from . import formengine

    if not isinstance(value, dict):
        return None, f"{prefix}Un objet est attendu."
    kept, errors = formengine.validate_submission(rdef, value)
    for key, message in errors.items():
        return kept, f"{prefix}{labels.get(key, key)} : {message}"
    return kept, ""


def _details(spec: dict, item: dict | None) -> tuple[dict, dict]:
    """The small form an option opens (the shared sub-fields, then its own) and the labels of its fields."""
    parts = [*spec.get("parts", []), *((item or {}).get("parts", []))]
    return row_definition(parts), {
        p["key"]: p.get("label") or p["key"] for p in parts if p.get("type") not in BLOCK_PARTS
    }


def _known(items: dict, field: dict, v) -> dict | None:
    """The option a value stands for. When the form field reads its options from a service, a value the fixed list does not know
    is taken as a dynamic option (the server never calls the service while a form is being submitted: only its shape is checked)."""
    if not isinstance(v, str):
        return None
    if v in items:
        return items[v]
    return {} if "source" in field and 0 < len(v) <= 200 else None


def _choice(field: dict, spec: dict, value):
    """One choice: the value alone, or `{value, …details}` when the control (or the option) has details."""
    items = {o["value"]: o for o in items_of(field)}
    raw = {"value": value} if isinstance(value, str) else value
    if not isinstance(raw, dict):
        return value, "Un choix est attendu."
    v = raw.get("value")
    if v in (None, ""):
        return {}, "Ce champ est obligatoire." if field.get("required") else ""
    item = _known(items, field, v)
    if item is None:
        return value, "Choix non proposé."
    if item.get("disabled"):
        return value, "Choix indisponible."
    if not has_details(spec):
        return v, ""
    rdef, labels = _details(spec, item)
    kept, problem = _row(rdef, labels, {k: x for k, x in raw.items() if k != "value"}, f"{item.get('label') or v} — ")
    return ({"value": v, **(kept or {})} if not problem else value), problem


def _repeat_rows(rdef: dict, labels: dict, value: list) -> tuple[list[dict], str]:
    """The lines of a repeated control: blank lines dropped, each line checked. On a problem: (lines so far, message)."""
    rows: list[dict] = []
    for i, raw in enumerate(value):
        if isinstance(raw, dict) and all(v in (None, "", [], False, {}) for v in raw.values()):
            continue  # a blank line is not a line (and its required sub-fields are not asked)
        kept, problem = _row(rdef, labels, raw, f"Ligne {i + 1} — ")
        if problem:
            return rows, problem
        if kept:  # a blank line is not a line
            rows.append(kept)
    return rows, ""


def _picked_items(field: dict, spec: dict, value: list) -> tuple[list, str]:
    """The boxes ticked: known, once, available, with the details of each; ordered as the control wants. On a problem:
    (the value as sent, message)."""
    items = {o["value"]: o for o in items_of(field)}
    details = has_details(spec)
    picked: dict[object, dict] = {}  # clés : valeurs des choix (texte ou nombre)
    for raw in value:
        v = raw.get("value") if isinstance(raw, dict) else raw
        item = _known(items, field, v)
        if item is None:
            return value, "Choix non proposé."
        if v in picked:
            return value, "Choix en double."
        if item.get("disabled"):
            return value, "Choix indisponible."
        if details:
            extra = {k: x for k, x in raw.items() if k != "value"} if isinstance(raw, dict) else {}
            odef, olabels = _details(spec, item)
            kept, problem = _row(odef, olabels, extra, f"{item.get('label') or v} — ")
            if problem:
                return value, problem
            picked[v] = {"value": v, **(kept or {})}
        else:
            picked[v] = {"value": v}
    # the dual list lets the person ORDER what they chose: the order sent is the value
    if spec.get("display") == "dual":
        ordered = list(picked.values())
    else:
        ordered = [picked[v] for v in items if v in picked]  # in the order of the list, whatever order was sent
        ordered += [p for v, p in picked.items() if v not in items]  # options of the service: in the order sent
    return (ordered if details else [p["value"] for p in ordered]), ""


def process(field: dict, value):
    """(the value as the server keeps it, a message if it is not acceptable). Hidden and unknown sub-values are dropped, calculated
    ones are computed, blank lines are ignored."""
    spec = field["control"]["spec"]
    mode, parts = spec["mode"], spec.get("parts", [])
    rdef = row_definition(parts)
    labels = {p["key"]: p.get("label") or p["key"] for p in parts if p.get("type") not in BLOCK_PARTS}
    if mode == "group":
        if not isinstance(value, dict):
            return value, "Un objet est attendu."
        return _row(rdef, labels, value, "")
    if mode == "choice":
        return _choice(field, spec, value)
    if not isinstance(value, list):
        return value, "Une liste est attendue."
    floor = max(spec.get("min", 0), 1 if field.get("required") else 0)
    cap = MAX_ROWS if mode == "repeat" else MAX_ITEMS
    ceiling = spec.get("max", cap)
    if len(value) > cap * 2:
        return value, "Trop d'éléments."
    if mode == "repeat":
        result, problem = _repeat_rows(rdef, labels, value)
        what = "ligne"
    else:
        result, problem = _picked_items(field, spec, value)
        what = "choix"
    if problem:
        return result, problem
    if len(result) < floor:
        return result, f"Au moins {floor} {what}(s)."
    if len(result) > ceiling:
        return result, f"Au plus {ceiling} {what}(s)."
    return result, ""
