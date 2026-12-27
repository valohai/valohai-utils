import sys

from valohai.internals.global_state_loader import parse_overrides_from_cli


def test_hyphenated_parameters_keep_their_names(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "hello.py",
            "--my-param=666",
            "--my_param=other",
            "--use-cache",
            "--class-names=cat,dog",
        ],
    )

    _, parameters = parse_overrides_from_cli(
        input_names=set(),
        parameters={
            "my-param": "123",
            "my_param": "default",
            "use-cache": False,
            "class-names": [],
        },
    )

    assert parameters == {
        "my-param": "666",
        "my_param": "other",
        "use-cache": True,
        "class-names": ["cat", "dog"],
    }


def test_hyphenated_input_keeps_its_name(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["hello.py", "--my-input", "a.txt", "b.txt"])

    inputs, _ = parse_overrides_from_cli(input_names={"my-input"}, parameters={})

    assert inputs == {"my-input": ["a.txt", "b.txt"]}
