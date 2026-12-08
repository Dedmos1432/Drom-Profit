"""Selected one-at-a-time source mutations with pristine baselines and restoration."""
import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
WEB_COPY = ROOT / "deploy/.local/r3/source/web"
ARTIFACTS = BACKEND / ".local/r3-tests"
FIX_ARTIFACTS = BACKEND / ".local/r3-fix-tests"
FIX_WEB_COPY = ROOT / "deploy/.local/r3-fix/source/web"
DOMAIN = "backend/app/domain.py"
STORE = "backend/app/store.py"
ROUTER = "backend/app/services/import_modes.py"
FORMS = "web/src/widgets/car-records/forms.ts"
DIALOGS = "web/src/widgets/car-records/RecordDialogs.tsx"
PRESENTATION = "web/src/entities/comparison/presentation.ts"
WRITE = "web/src/entities/comparison/useWrite.ts"


@dataclass(frozen=True)
class Mutation:
    id: str
    group: str
    path: str
    name: str
    before: str
    after: str


MUTATIONS = [
    Mutation("B01", "money", DOMAIN, "Сложить преимущество", "comparison_total=acquisition - value", "comparison_total=acquisition + value"),
    Mutation("B02", "money", DOMAIN, "Дважды применить скидку", "comparison_total=acquisition - value",
             "comparison_total=acquisition - value - (price - purchase)"),
    Mutation("B03", "money", DOMAIN, "Учесть исключённый расход", 'for row in expenses if row["included"]]', "for row in expenses]"),
    Mutation("B04", "money", DOMAIN, "Уравнять null и ноль в U", 'sum(row["amount"] is None for row in included_expenses)',
             'sum(row["amount"] in (None, 0) for row in included_expenses)'),
    Mutation("B05", "money", DOMAIN, "Поменять P и Q в ответе", "listing_price=price, purchase_price=purchase",
             "listing_price=purchase, purchase_price=price"),
    Mutation("B06", "linked", DOMAIN, "Сохранить связанный расход после удаления источника",
             "if source is None:\n                continue", 'if source is None:\n                if row["origin"] != "automatic":\n                    kept.append(row)\n                continue'),
    Mutation("B07", "linked", DOMAIN, "Удалить ручной расход вне плана", '    refresh(after, negotiated_price)\n',
             '    if operation == "putTechnicalStatus":\n        after["expenses"] = [row for row in after["expenses"] if row["origin"] != "manual"]\n    refresh(after, negotiated_price)\n'),
    Mutation("B08", "linked", DOMAIN, "Сохранить устаревшее автоматическое преимущество",
             "if source is None:\n                continue", 'if source is None:\n                if row["origin"] == "automatic":\n                    kept.append(row)\n                continue'),
    Mutation("B09", "write", STORE, "Подтвердить со старой revision", 'if old["revision"] != revision:',
             'if old["revision"] != revision and confirmation_token is None:'),
    Mutation("B10", "linked", DOMAIN, "Убрать связанный расход из существующего плана",
             '            items.append(loss(kind, row["id"], row["title"], row["amount"], row["included"]))',
             '            if kind != "expense":\n                items.append(loss(kind, row["id"], row["title"], row["amount"], row["included"]))'),
    Mutation("B11", "write", STORE, "Потерять результат завершённой операции",
             "    if existing:\n        db.rollback()\n        return existing\n    car_id",
             "    if existing:\n        raise _conflict(\"replay_invalidated\")\n    car_id"),
    Mutation("B12", "mode", ROUTER, "Отвергнуть зарегистрированное Demo в Showcase",
             'target["provider_mode"] == "demo" and self.mode != "live"',
             'target["provider_mode"] == "demo" and self.mode == "demo"'),
    Mutation("B13", "mode", ROUTER, "Потерять тип ошибки локальной фикстуры",
             'if self.mode != "live" or error.code != "listing_unavailable":\n                    raise',
             'if self.mode != "live" or error.code != "listing_unavailable":\n                    raise APIError(400, "invalid_url", DEMO_ONLY)'),
    Mutation("W01", "loss", PRESENTATION, "Убрать локализацию pledge",
             "  pledge: ['Наличие залога', 'Залог'],\n", ""),
    Mutation("W02", "flow", FORMS, "Перепутать unchecked и clear в редакторе ДТП",
             "unchecked: 'Не проверено', clear: 'Не обнаружены'", "unchecked: 'Не обнаружены', clear: 'Не проверено'"),
    Mutation("W03", "api", "web/src/shared/api/client.ts", "Потерять Retry-After при разборе ответа",
             "response.headers.get('Retry-After') ?? ''", "''"),
    Mutation("W04", "flow", WRITE, "Показать отказ корректной demo-ссылки как invalid_url",
             "missing_price: 'Не удалось получить цену автомобиля из объявления'",
             "missing_price: 'Укажите корректную ссылку на объявление'"),
    Mutation("W05", "loss", "web/src/widgets/car-records/confirmation-losses.ts", "Не связать расход с недостатком",
             "parent = groups.get(identity('defect', position.technical_defect_id));", "parent = undefined;"),
    Mutation("W06", "flow", WRITE, "Не обновить данные при revision conflict",
             "problem.code === 'revision_conflict' || problem.code === 'replay_invalidated'",
             "problem.code === 'replay_invalidated'"),
    Mutation("W07", "flow", WRITE, "Создать новый ключ при повторе после ошибки",
             "return run(sameCommand ? saved : attempt(command, revision), done);",
             "return run(attempt(command, revision), done);"),
    Mutation("W08", "photo", "web/src/entities/vehicle/photos.ts", "Не преобразовать локальную demo-фотографию",
             "return import.meta.env.BASE_URL + url.pathname.slice(1);", "return url.href;"),
    Mutation("W09", "flow", "web/src/widgets/car-records/NegotiationPanel.tsx", "Показать отсутствующую скидку как 0 ₽",
             "displayedDiscount === null ? '—' : rubles(displayedDiscount)", "rubles(displayedDiscount ?? 0)"),
    Mutation("W10", "flow", "web/src/entities/comparison/economy.ts", "Потерять отображение неположительной цели",
             "if (target <= 0) return", "if (target < 0) return"),
    Mutation("W11", "flow", DIALOGS, "Скрыть явно сохранённую нулевую оценку в плане",
             "if (item.amount !== null) return rubles(item.amount);", "if (item.amount) return rubles(item.amount);"),
]
PYTEST = {
    "money": ["tests/test_core_domain.py", "tests/test_negotiation_v2.py", "-k",
              "economic_vector or economic_examples or partial_import or group_cap"],
    "linked": ["tests/test_core_domain.py", "tests/test_core_demo_domain_http.py", "tests/test_core_http.py", "-k",
               "lifecycle or linked_sources or found_status or six_benefits or reset_structured"],
    "write": ["tests/test_core_http.py", "tests/test_negotiation_v2.py"],
    "mode": ["tests/test_import_modes.py"],
}
VITEST = {
    "loss": ["src/widgets/car-records/confirmation-losses.test.ts"],
    "api": ["src/shared/api/client.test.ts", "src/mocks/mvp-handlers.test.ts"],
    "photo": ["src/mocks/demo.test.ts"],
    "flow": ["src/app/comparison-flow.test.tsx"],
}


def process(args, directory, log):
    try:
        result = subprocess.run(args, cwd=directory, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=160, check=False)
    except subprocess.TimeoutExpired as error:
        log.write_text(str(error), encoding="utf-8")
        return {"result": "timeout", "exit": None, "failed_tests": []}
    output = result.stdout + "\n" + result.stderr
    log.write_text(output, encoding="utf-8")
    clean = re.sub(r"\x1b\[[0-9;]*m", "", output)
    failed = re.findall(r"^FAILED (\S+)|^\s*FAIL\s+(\S.*? > .+)$", clean, re.MULTILINE)
    tests = [backend or web for backend, web in failed]
    empty = "no tests ran" in clean or "No test files found" in clean
    if "Test timed out in " in clean:
        status = "timeout"
    elif empty:
        status = "uncovered"
    elif result.returncode == 0:
        status = "survived"
    else:
        status = "killed" if tests and result.returncode == 1 else "invalid"
    return {"result": status, "exit": result.returncode, "failed_tests": list(dict.fromkeys(tests))}


def run(kind, selected, witnesses=False, fix=False):
    artifacts = FIX_ARTIFACTS if fix else ARTIFACTS
    web_copy = FIX_WEB_COPY if fix else WEB_COPY
    project = "drom-r3-fix-tests" if fix else "drom-r3-tests"
    profile = project.removeprefix("drom-")
    compose = ["docker", "compose", "--env-file", f".local/{profile}/compose.env",
               "-p", project, "-f", "compose.yaml", "-f", f".local/{profile}-networks.yaml",
               "--profile", "test"]
    if kind == "backend":
        scratch = artifacts / "mutation-app"
        shutil.copytree(BACKEND / "app", scratch, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        networks = [project + "_test-database", project + "_test-redis"]
        internal = subprocess.check_output(["docker", "network", "inspect", *networks,
                                            "--format", "{{.Internal}}"], text=True).split()
        if internal != ["true", "true"]:
            raise RuntimeError("The disposable Compose project must use internal networks")
        directory = BACKEND
        tests_path = BACKEND / "tests"
        targets = PYTEST
        if fix:
            targets = PYTEST | {
                "linked": PYTEST["linked"][:3] + ["tests/test_confirmation_plan.py", "-k",
                                                 PYTEST["linked"][-1] + " or same_title_defects"],
                "write": PYTEST["write"] + ["tests/test_confirmation_plan.py::test_revised_card_rejects_prior_confirmation"],
            }
        if witnesses:
            tests_path = ARTIFACTS / "with-witnesses"
            shutil.copytree(BACKEND / "tests", tests_path, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copyfile(Path(__file__).with_name("witnesses.py"), tests_path / "r3_witnesses.py")
            witness_targets = ["tests/r3_witnesses.py", "-k",
                               "test_status_reset_preserves_manual_expense or test_revised_card_rejects_prior_confirmation"]
            targets = {"linked": witness_targets, "write": witness_targets}
        command = compose + ["run", "--rm", "--no-deps", "-e", "PYTHONDONTWRITEBYTECODE=1",
                            "-v", f"{scratch}:/srv/backend/app:ro",
                            "-v", f"{tests_path}:/srv/backend/tests:ro", "tests",
                            "python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short"]
        locate = lambda path: scratch / Path(path).relative_to("backend/app")
    else:
        directory = web_copy
        targets = {"flow": ["src/r3-witnesses.test.ts"]} if witnesses else VITEST
        if fix:
            targets = VITEST | {"fix-flow": ["src/widgets/car-records/confirmation-regressions.test.tsx"]}
            selected = [
                replace(mut, group="fix-flow") if mut.id in {"W02", "W04", "W09", "W10", "W11"} else mut
                for mut in selected
            ]
        command = ["node", "node_modules/vitest/vitest.mjs", "run", "--reporter=default"]
        locate = lambda path: directory / Path(path).relative_to("web")
    logs = artifacts / (f"mutation-{kind}-witnesses" if witnesses else f"mutation-{kind}")
    logs.mkdir(parents=True, exist_ok=True)
    records = []
    for group in dict.fromkeys(mut.group for mut in selected):
        baseline = process(command + targets[group], directory, logs / f"baseline-{group}.log")
        print(f"{kind} baseline {group}: {baseline['result']}", flush=True)
        if baseline["result"] != "survived":
            raise RuntimeError(f"Unchanged baseline failed: {group}. See {logs}")
    for mut in selected:
        path = locate(mut.path)
        if not path.resolve().is_relative_to((scratch if kind == "backend" else directory).resolve()):
            raise RuntimeError(f"Mutation path leaves the disposable source copy: {mut.id}")
        original = path.read_bytes()
        source = original.decode("utf-8").replace("\r\n", "\n")
        if source != (ROOT / mut.path).read_text(encoding="utf-8"):
            raise RuntimeError(f"Mutation requires pristine source in the disposable copy: {mut.id}")
        if source.count(mut.before) != 1:
            raise RuntimeError(f"Expected a single match for {mut.id} in {mut.path}")
        changed = source.replace(mut.before, mut.after)
        if b"\r\n" in original:
            changed = changed.replace("\n", "\r\n")
        try:
            path.write_bytes(changed.encode("utf-8"))
            result = process(command + targets[mut.group], directory, logs / f"{mut.id}.log")
        finally:
            path.write_bytes(original)
        if path.read_bytes() != original:
            raise RuntimeError(f"Restoration differs from the original source for {mut.id}")
        records.append(dict(id=mut.id, group=mut.group, path=mut.path, name=mut.name, **result))
        print(f"{mut.id} {result['result']}: {', '.join(result['failed_tests'][:2])}", flush=True)
        (logs / "results.json").write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("backend", "web"))
    parser.add_argument("--only", nargs="+", help="Run the same baselines and only these mutation IDs")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--witnesses", action="store_true", help="Run the historical independent R3 scenarios")
    mode.add_argument("--fix", action="store_true", help="Use the isolated R3-Fix stand and normal regression tests")
    args = parser.parse_args()
    prefix = "B" if args.kind == "backend" else "W"
    candidates = [mut for mut in MUTATIONS if mut.id.startswith(prefix)]
    selected = [mut for mut in candidates if not args.only or mut.id in args.only]
    if not selected or (args.only and set(args.only) != {mut.id for mut in selected}):
        parser.error("Choose mutation IDs belonging to the selected kind")
    allowed = {"B07", "B09"} if args.kind == "backend" else {"W02", "W04", "W10"}
    if args.witnesses and set(mut.id for mut in selected) - allowed:
        parser.error(f"--witnesses supports only {', '.join(sorted(allowed))}")
    if args.kind == "web" and args.witnesses:
        path = WEB_COPY / "src/r3-witnesses.test.ts"
        with path.open("xb") as target:
            target.write(Path(__file__).with_name("web-witnesses.ts").read_bytes())
        try:
            run(args.kind, selected, args.witnesses)
        finally:
            path.unlink()
    else:
        run(args.kind, selected, args.witnesses, args.fix)


if __name__ == "__main__":
    main()
