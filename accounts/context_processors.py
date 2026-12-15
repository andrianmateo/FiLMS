from django.conf import settings


def films(request):
    return {"ai_demo_mode": bool(settings.AI_MOCK), "show_demo_banner": bool(settings.AI_MOCK and settings.SHOW_DEMO_BANNER)}
