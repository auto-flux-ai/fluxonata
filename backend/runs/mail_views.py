"""Envoi d'e-mails de la plateforme (notifications des approbateurs) : un serveur SMTP unique, réglé ici par un administrateur de la
plateforme. Le mot de passe n'est jamais renvoyé. L'essai d'envoi passe par la file comme tout envoi : le processus web n'envoie rien."""

from django.db.models import Count
from rest_framework import serializers
from rest_framework.response import Response

from audit.models import record
from tenancy.platform_views import _Guarded

from .models import MailSettings


def _row(s: MailSettings) -> dict:
    from . import mail_out
    from .models import MailOutbox

    counts = dict(MailOutbox.objects.values_list("status").annotate(n=Count("id")))
    last_test = MailOutbox.objects.filter(kind="test").order_by("-id").first()
    last_error = MailOutbox.objects.filter(status="failed").order_by("-id").first()
    return {
        "enabled": s.enabled,
        "host": s.host,
        "port": s.port,
        "tls": s.tls,
        "username": s.username,
        "has_secret": bool(s.secret_ciphertext),
        "from_address": s.from_address,
        "from_name": s.from_name,
        "subject_template": s.subject_template,
        "body_template": s.body_template,
        "tokens": list(mail_out.TOKENS),
        "configured": s.configured,
        "queue": {
            "pending": counts.get("pending", 0),
            "sent": counts.get("sent", 0),
            "failed": counts.get("failed", 0),
        },
        "last_test": {"status": last_test.status, "error": last_test.last_error, "at": last_test.created_at}
        if last_test
        else None,
        "last_failure": {"to": last_error.to_address, "error": last_error.last_error, "at": last_error.created_at}
        if last_error
        else None,
    }


class MailSettingsSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(required=False)
    host = serializers.CharField(max_length=200, required=False, allow_blank=True)
    port = serializers.IntegerField(min_value=1, max_value=65535, required=False)
    tls = serializers.ChoiceField(choices=["ssl", "starttls"], required=False)
    username = serializers.CharField(max_length=200, required=False, allow_blank=True)
    secret = serializers.CharField(max_length=500, required=False, allow_blank=True, write_only=True)
    from_address = serializers.CharField(max_length=254, required=False, allow_blank=True)
    from_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    subject_template = serializers.CharField(max_length=200, required=False)
    body_template = serializers.CharField(max_length=20000, required=False)

    def validate_host(self, v):
        v = v.strip().lower()
        if any(c in v for c in " /\\:@\r\n") or (v and "." not in v and not v.isalnum()):
            raise serializers.ValidationError("Un nom de serveur ou une adresse IP, sans protocole ni port.")
        return v

    def validate_from_address(self, v):
        from .smtp_node import SmtpStepError, clean_address

        if not v:
            return v
        try:
            return clean_address(v, "expéditeur")
        except SmtpStepError as exc:
            raise serializers.ValidationError(exc.message) from None

    def validate_from_name(self, v):
        if any(c in v for c in "\r\n\x00"):
            raise serializers.ValidationError("Une seule ligne.")
        return v

    def validate_subject_template(self, v):
        if not v.strip() or any(c in v for c in "\r\n\x00"):
            raise serializers.ValidationError("Objet requis, sur une seule ligne.")
        return v

    def validate_body_template(self, v):
        if not v.strip():
            raise serializers.ValidationError("Corps requis.")
        return v


class MailSettingsView(_Guarded):
    serializer_class = MailSettingsSerializer

    def get(self, request):
        return Response(_row(MailSettings.get()))

    def put(self, request):
        ser = MailSettingsSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        s = MailSettings.get()
        secret = d.pop("secret", "")
        for field, value in d.items():
            setattr(s, field, value)
        if secret:
            s.set_secret(secret)  # vide : on garde l'ancien
        if s.enabled and not s.configured:
            raise serializers.ValidationError(
                {"enabled": "Pour activer l'envoi : serveur, identifiant, mot de passe et adresse d'expéditeur."}
            )
        s.updated_by = request.user
        s.save()
        record(
            "platform.mail_settings",
            actor=request.user,
            enabled=s.enabled,
            host=s.host,
            port=s.port,
            tls=s.tls,
            secret_changed=bool(secret),
        )
        return Response(_row(s))


class MailTestSerializer(serializers.Serializer):
    to = serializers.CharField(max_length=254)


class MailTestView(_Guarded):
    serializer_class = MailTestSerializer

    def post(self, request):
        from runs import mail_out

        from .smtp_node import SmtpStepError

        ser = MailTestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        s = MailSettings.get()
        if not s.configured:
            raise serializers.ValidationError(
                {"to": "Renseignez d'abord le serveur, l'identifiant, le mot de passe et l'expéditeur."}
            )
        try:
            row = mail_out.enqueue_test(ser.validated_data["to"], request.user)
        except SmtpStepError as exc:
            raise serializers.ValidationError({"to": exc.message}) from None
        record("platform.mail_test", actor=request.user, to=row.to_address)
        return Response({"queued": True, "id": row.pk}, status=202)


class MailPreviewSerializer(serializers.Serializer):
    subject_template = serializers.CharField(max_length=200)
    body_template = serializers.CharField(max_length=20000)


class MailPreviewView(_Guarded):
    """Le message tel qu'il partirait, avec une demande d'exemple : rendu par le serveur (le même moteur que les modèles de document),
    rien n'est enregistré ni envoyé."""

    serializer_class = MailPreviewSerializer

    def post(self, request):
        from . import mail_out
        from .model_docs import ModelError

        ser = MailPreviewSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            mail = mail_out.compose(
                ser.validated_data["subject_template"], ser.validated_data["body_template"], mail_out.SAMPLE
            )
        except ModelError as exc:
            raise serializers.ValidationError({"body_template": exc.message}) from None
        s = MailSettings.get()
        return Response(
            {
                "subject": mail["subject"],
                "html": mail["html"],
                "from": f"{s.from_name} <{s.from_address}>" if s.from_name and s.from_address else s.from_address,
            }
        )
