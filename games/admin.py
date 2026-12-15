from django.contrib import admin

from .models import Badge, GameAttempt, StudentBadge

admin.site.register(Badge)
admin.site.register(GameAttempt)
admin.site.register(StudentBadge)
