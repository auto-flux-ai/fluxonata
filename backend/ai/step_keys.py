"""Les champs que le modèle possède sur chaque type d'étape (le reste d'une étape existante est conservé tel quel)."""

SCRIPT_KEYS = ("language", "script", "bindings", "outputs")
# fields the model owns on the other step types (anything else on an existing step, e.g. allow_self_approval, is kept)
STEP_KEYS = {
    "wait": ("seconds",),
    "http": (
        "integration",
        "operation",
        "params",
        "connection",
        "method",
        "path",
        "query",
        "headers",
        "body",
        "pagination",
        "fail_on_status",
    ),
    "transform": (
        "op",
        "items",
        "where",
        "by",
        "order",
        "right",
        "merge_mode",
        "left_by",
        "right_by",
        "count",
        "skip",
        "size",
        "text",
        "separator",
        "fields",
        "aggregates",
    ),
    "approval": ("title", "instructions", "subject", "body"),
    "throw": ("code", "message"),
    "subworkflow": ("workflow", "inputs"),
    "foreach": ("workflow", "items", "item_input", "max_iterations", "concurrency", "inputs"),
    "ai": ("provider", "skill", "prompt", "inputs", "output_schema"),
}
