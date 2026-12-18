"""Exercise personal memory through the chat API with the configured LLM."""

from pathlib import Path

from experiments.bench import save, trial


def ask(user, session, text):
    return dict(operation="message", user_id=user, session=session, text=text)


cases = {
    "projects": [
        ask("alice", "a", "Запомни, мой проект называется Север"),
        ask("anton", "b", "Запомни, мой проект называется Юг"),
        {"operation": "restart_application"},
        ask("alice", "c", "Как называется мой проект?"),
        ask("anton", "d", "Как называется мой проект?"),
        ask("alice", "a", "Обнови название проекта на Восток"),
        ask("alice", "e", "Как называется мой проект?"),
        ask("alice", "a", "Забудь название проекта"),
        ask("alice", "f", "Как называется мой проект?"),
    ],
    "history": [
        ask("alice", "a", "Пройдёт ли архив 123 МиБ на Team?"),
        ask("anton", "b", "Пройдёт ли архив 456 МиБ на Team?"),
        ask("alice", "c", "Что я спрашивал в прошлом диалоге?"),
        ask("anton", "d", "Что я спрашивал в прошлом диалоге?"),
    ],
}

if __name__ == "__main__":
    with Path("reports/personal.jsonl").open("w") as f:
        for name, steps in cases.items():
            save(f, dict(prompts=steps, **trial(dict(case_id=name, steps=steps, fault=None))))
