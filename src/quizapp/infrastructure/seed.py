from collections.abc import Callable
from uuid import uuid4

from quizapp.domain.entities import Option, Question, Quiz
from quizapp.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork

# Each question is (text, explanation, ((option_text, is_correct), ...)).
SEED_QUIZZES: tuple[tuple[str, tuple[tuple[str, str, tuple[tuple[str, bool], ...]], ...]], ...] = (
    (
        "AI Development Basics",
        (
            (
                "What does a prompt primarily provide to a language model?",
                "A prompt is the input text that steers the model's response.",
                (
                    ("Instructions and context for the model", True),
                    ("The model's trained weights", False),
                    ("A database connection string", False),
                ),
            ),
            (
                "What is a token in most language models?",
                "Models read and generate text as tokens, which are sub-word units.",
                (
                    ("A sub-word unit of text", True),
                    ("An API authentication key", False),
                    ("A complete paragraph", False),
                ),
            ),
            (
                "What does temperature control during sampling?",
                "Higher temperature increases randomness in the chosen tokens.",
                (
                    ("The randomness of the output", True),
                    ("The maximum file size", False),
                    ("The number of GPUs used", False),
                ),
            ),
            (
                "Why is a context window limited?",
                "The model can only attend to a fixed number of tokens at once.",
                (
                    ("Attention cost and model design cap the tokens it can process", True),
                    ("Browsers restrict the page size", False),
                    ("Licenses limit the answer length", False),
                ),
            ),
            (
                "What is the main risk of trusting model output without review?",
                "Models can produce plausible but incorrect code or facts.",
                (
                    ("It can be plausible but wrong", True),
                    ("It always runs slower", False),
                    ("It cannot be stored in git", False),
                ),
            ),
        ),
    ),
    (
        "Secure AI-Assisted Coding",
        (
            (
                "Which item should never be pasted into a public AI chat?",
                "Secrets such as API keys and passwords must stay out of prompts.",
                (
                    ("A production API key", True),
                    ("A generic function signature", False),
                    ("A public code sample", False),
                ),
            ),
            (
                "What should you do with AI-generated code before merging?",
                "Generated code needs the same review and tests as any other change.",
                (
                    ("Review and test it like any other change", True),
                    ("Merge it directly because it is generated", False),
                    ("Disable the test suite for it", False),
                ),
            ),
            (
                "What is a safe way to supply secrets to an application?",
                "Environment variables or a secret manager keep secrets out of source control.",
                (
                    ("Environment variables or a secret manager", True),
                    ("A constant in source code", False),
                    ("A comment in the README", False),
                ),
            ),
            (
                "Why should AI-suggested SQL be parameterised?",
                "Parameters stop user input from being interpreted as SQL.",
                (
                    ("To prevent SQL injection", True),
                    ("To make queries run on SQLite only", False),
                    ("To disable indexes", False),
                ),
            ),
            (
                "Which check helps catch insecure dependencies suggested by an assistant?",
                "Dependency audits flag packages with known vulnerabilities.",
                (
                    ("A dependency vulnerability audit", True),
                    ("Renaming the package", False),
                    ("Removing the lockfile", False),
                ),
            ),
        ),
    ),
)


def seed_quizzes(uow_factory: Callable[[], SqlAlchemyUnitOfWork]) -> int:
    with uow_factory() as uow:
        existing_titles = uow.quizzes.existing_titles()
        added = 0
        for title, question_specs in SEED_QUIZZES:
            if title in existing_titles:
                continue
            questions = tuple(
                Question(
                    id=uuid4(),
                    text=text,
                    explanation=explanation,
                    options=tuple(
                        Option(id=uuid4(), text=option_text, is_correct=is_correct)
                        for option_text, is_correct in options
                    ),
                )
                for text, explanation, options in question_specs
            )
            uow.quizzes.add(Quiz(id=uuid4(), title=title, questions=questions))
            added += 1
        uow.commit()
    return added
