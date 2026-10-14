"""고정 분할과 계약 위반을 합성 입력으로 검증한다. 실제 데이터 적합성 검증은 아니다."""

import json
from pathlib import Path

import pytest

from kodfc.cpu_baseline import evaluate_cpu_baseline, validate_cpu_contract
from kodfc.errors import KODFCError


def test_loader_rejects_duplicate_keys_and_symlinks(tmp_path: Path) -> None:
    from kodfc.cpu_baseline import load_cpu_contract

    path = tmp_path / "contract.json"
    path.write_text('{"recipe": "a", "recipe": "b"}')
    with pytest.raises(KODFCError, match="CPU_CONTRACT_INVALID"):
        load_cpu_contract(path)
    link = tmp_path / "link.json"
    link.symlink_to(path)
    with pytest.raises(KODFCError, match="CPU_CONTRACT_INVALID"):
        load_cpu_contract(link)


CONTRACT = json.loads(
    (Path(__file__).parent / "fixtures/local-input/model.synthetic.json").read_text()
)
DATA = b"month_index,count\n0,10\n1,12\n2,14\n3,16\n4,18\n"


def test_holdout_does_not_change_fit() -> None:
    result = evaluate_cpu_baseline(DATA, CONTRACT)
    assert result["slope"] == 2 and result["intercept"] == 10 and result["mae"] == 0
    changed = evaluate_cpu_baseline(DATA.replace(b"3,16\n4,18", b"3,116\n4,118"), CONTRACT)
    assert changed["slope"] == 2 and changed["intercept"] == 10 and changed["mae"] == 100
    assert not changed["fit_uses_evaluation_rows"]
    assert changed["fitness"] == "not_assessed" and not changed["units_verified"]


def test_integer_valued_json_numbers_are_normalized_after_validation() -> None:
    contract = CONTRACT | {"expected_rows": 5.0, "training_rows": 3.0}
    normalized = validate_cpu_contract(contract)
    assert type(normalized["expected_rows"]) is int
    assert type(normalized["training_rows"]) is int
    assert evaluate_cpu_baseline(DATA, contract) == evaluate_cpu_baseline(DATA, CONTRACT)


@pytest.mark.parametrize("field", ["expected_rows", "training_rows"])
@pytest.mark.parametrize("value", [3.5, True, "3"])
def test_row_counts_are_not_coerced_before_validation(field: str, value: object) -> None:
    with pytest.raises(KODFCError, match="CPU_CONTRACT_INVALID"):
        validate_cpu_contract(CONTRACT | {field: value})


@pytest.mark.parametrize(
    "data",
    [
        DATA.replace(b"month_index,count", b"month_index,month_index"),
        DATA.replace(b"1,12", b"0,12"),
        DATA.replace(b"1,12", b"1,nan"),
        DATA.replace(b"1,12", b"1,inf"),
        DATA.replace(b"1,12", b"1,"),
        DATA.replace(b"1,12", b"1,12,extra"),
        DATA + b"5,20\n",
        DATA.replace(b"4,18\n", b""),
        b"\xff",
    ],
)
def test_invalid_inputs_are_rejected_without_echoing_values(data: bytes) -> None:
    with pytest.raises(KODFCError, match="CPU_INPUT_INVALID") as error:
        evaluate_cpu_baseline(data, CONTRACT)
    assert "nan" not in str(error.value) and "extra" not in str(error.value)


def test_recipe_and_split_are_not_arbitrary() -> None:
    for changed in ({"recipe": "shell"}, {"training_rows": 5}, {"command": "echo secret"}):
        with pytest.raises(KODFCError, match="CPU_CONTRACT_INVALID"):
            validate_cpu_contract(CONTRACT | changed)
