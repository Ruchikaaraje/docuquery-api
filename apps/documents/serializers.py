from rest_framework import serializers
from .models import Document

class DocumentSerializer(serializers.ModelSerializer):
    title = serializers.CharField(max_length=255, required=False, allow_blank=True)

    class Meta:
        model = Document
        fields = ("id", "title", "file", "page_count", "is_indexed", "created_at")
        read_only_fields = ("id", "page_count", "is_indexed", "created_at")

    def validate_file(self, value):
        if not value.name.lower().endswith(".pdf"):
            raise serializers.ValidationError("Only PDF files are supported.")
        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File size must be under 10 MB.")
        return value
