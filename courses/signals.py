"""Remove an uploaded file from disk whenever its module is deleted.

This runs for every way a module can disappear: deleting the module itself, deleting its course,
or any other cascade. Without it, deleted courses would leave their uploaded files behind.
"""
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Module


def _remove(storage, name):
    try:
        storage.delete(name)
    except Exception:  # the file is already gone; nothing to clean up
        pass


@receiver(post_delete, sender=Module)
def delete_uploaded_file(sender, instance, **kwargs):
    name = instance.file.name
    if name:
        storage = instance.file.storage
        # wait until the database delete is committed, so a rolled-back delete never loses a file
        transaction.on_commit(lambda: _remove(storage, name))
