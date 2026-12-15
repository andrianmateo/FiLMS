"""Save AI output for a module as *pending* items that faculty must review."""
from django.db import transaction
from django.utils import timezone

from ..models import Question, Summary
from . import ai


def generate_for_module(module):
    """Run the AI on a module and replace its previous summary and questions with new pending drafts.

    The AI call happens outside the database transaction. If it fails, the old drafts are left
    untouched and the reason is stored on the module so faculty can see it.
    """
    try:
        result = ai.generate(module.extracted_text)
    except ai.AIServiceError as exc:
        module.ai_error = str(exc)
        module.save(update_fields=["ai_error"])
        raise
    _replace_drafts(module, result)
    return result


@transaction.atomic
def _replace_drafts(module, result):
    module.summaries.all().delete()
    module.questions.all().delete()
    Summary.objects.create(module=module, content=result.summary, source=result.source)
    Question.objects.bulk_create(
        [
            Question(
                module=module,
                question_type=q["type"],
                text=q["text"],
                choices=q["choices"],
                correct_index=q["correct_index"],
                answer_text=q["answer_text"],
                explanation=q["explanation"],
                source=result.source,
            )
            for q in result.questions
        ]
    )
    module.ai_error = ""
    module.ai_generated_at = timezone.now()
    module.save(update_fields=["ai_error", "ai_generated_at"])
