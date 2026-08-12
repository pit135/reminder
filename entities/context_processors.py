from .models import Entity


def nav_entities(request):
    if not request.user.is_authenticated:
        return {}
    return {"nav_entities": Entity.objects.filter(is_active=True)}
