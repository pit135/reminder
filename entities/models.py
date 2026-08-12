from django.db import models

class Entity(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)
    color_tag = models.CharField(
        max_length=20,
        default="#7C3AED",
        help_text="Hex color used as badge/dot color for this entity",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        verbose_name_plural = "Entities"

    def __str__(self):
        return f"{self.code} — {self.name}"
