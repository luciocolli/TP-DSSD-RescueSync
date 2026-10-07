from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import IntegrityError, transaction
from rest_framework import serializers

from .models import ONG, Certification, Resource

User = get_user_model()


class CertificationSerializer(serializers.ModelSerializer):
    ong_tax_id = serializers.CharField(source="ong.tax_id", read_only=True)
    is_valid = serializers.BooleanField(read_only=True)

    class Meta:
        model = Certification
        fields = ["id", "ong_tax_id", "resource_type", "level", "valid_until", "is_valid"]


class ResourceSerializer(serializers.ModelSerializer):
    available = serializers.IntegerField(read_only=True)

    class Meta:
        model = Resource
        fields = ["resource_type", "total_quantity", "committed_quantity", "available"]


class ONGSerializer(serializers.ModelSerializer):
    class Meta:
        model = ONG
        fields = ["tax_id", "name", "contact_email", "is_enabled"]


class ONGDetailSerializer(ONGSerializer):
    certifications = CertificationSerializer(many=True, read_only=True)
    resources = ResourceSerializer(many=True, read_only=True)

    class Meta(ONGSerializer.Meta):
        fields = [*ONGSerializer.Meta.fields, "certifications", "resources"]


class DeclaredCertificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Certification
        fields = ["resource_type", "level", "valid_until"]


class DeclaredResourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Resource
        fields = ["resource_type", "total_quantity"]


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    tax_id = serializers.CharField(max_length=20)
    name = serializers.CharField(max_length=200)
    contact_email = serializers.EmailField(required=False, allow_blank=True, default="")
    certifications = DeclaredCertificationSerializer(many=True, required=False, max_length=50)
    resources = DeclaredResourceSerializer(many=True, required=False, max_length=50)

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("This username is already taken.")
        return value

    def validate_tax_id(self, value):
        if ONG.objects.filter(tax_id=value).exists():
            raise serializers.ValidationError("An ONG with this tax id already exists.")
        return value

    def validate_resources(self, value):
        types = [r["resource_type"] for r in value]
        if len(types) != len(set(types)):
            raise serializers.ValidationError("Duplicate resource_type.")
        return value

    def validate(self, attrs):
        validate_password(attrs["password"], user=User(username=attrs["username"]))
        return attrs

    def create(self, validated_data):
        certifications = validated_data.pop("certifications", [])
        resources = validated_data.pop("resources", [])
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    username=validated_data.pop("username"),
                    password=validated_data.pop("password"),
                )
                ong = ONG.objects.create(user=user, **validated_data)
                Certification.objects.bulk_create(
                    Certification(ong=ong, **c) for c in certifications
                )
                Resource.objects.bulk_create(Resource(ong=ong, **r) for r in resources)
        except IntegrityError as exc:
            # A concurrent registration won the race for the username or tax id.
            raise serializers.ValidationError("Username or tax id already registered.") from exc
        return ong
