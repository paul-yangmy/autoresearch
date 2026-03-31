"""
Skill evaluation harness for autoresearch-style skill optimization.
Fixed metric: skill_score (0.0-10.0, higher is better).

Usage:
    uv run skill_evaluate.py <skill_name>           # evaluate skill-optimize/<skill_name>
    uv run skill_evaluate.py <skill_name> --setup   # generate test cases (one-time)
    uv run skill_evaluate.py <skill_name> --setup --force  # regenerate test cases
"""

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import sys
import time
from dataclasses import dataclass

from openai import OpenAI

# ---------------------------------------------------------------------------
# Constants (fixed - do not modify)
# ---------------------------------------------------------------------------

N_TEST_CASES = 12
JUDGE_MODEL = os.environ.get("OPENAI_JUDGE_MODEL", "gpt-4.1")
EVAL_MODEL = os.environ.get("OPENAI_EVAL_MODEL", "gpt-4.1-mini")
MAX_RESPONSE_TOKENS = 1024
MAX_JUDGE_TOKENS = 300
SKILL_PROMPT_LIMIT = 12000
MAX_FILE_BYTES = 200_000

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent
SKILLS_ROOT = PROJECT_ROOT / "skills"
OPTIMIZED_ROOT = PROJECT_ROOT / "skill-optimize"
CACHE_ROOT = PROJECT_ROOT / ".cache" / "skill-optimize"

ALLOWED_EXTENSIONS = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".jinja",
    ".j2",
    ".tmpl",
    ".template",
    ".prompt",
}
IGNORED_DIRS = {
    ".git",
    ".cache",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
}


@dataclass(frozen=True)
class SkillTarget:
    name: str
    source_dir: pathlib.Path
    optimized_dir: pathlib.Path
    active_dir: pathlib.Path
    cache_dir: pathlib.Path


def _error(message: str) -> None:
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


def _make_client() -> OpenAI:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        _error("OPENAI_API_KEY environment variable is not set.")

    kwargs = {"api_key": api_key}
    base_url = os.environ.get("OPENAI_BASE_URL")
    if base_url:
        kwargs["base_url"] = base_url.rstrip("/")
    return OpenAI(**kwargs)


def resolve_skill_target(skill_arg: str) -> SkillTarget:
    raw_path = pathlib.Path(skill_arg)
    if raw_path.parts:
        if raw_path.parts[0] == "skills" and len(raw_path.parts) >= 2:
            skill_name = raw_path.parts[1]
        elif raw_path.parts[0] == "skill-optimize" and len(raw_path.parts) >= 2:
            skill_name = raw_path.parts[1]
        else:
            skill_name = raw_path.name
    else:
        skill_name = skill_arg

    if not skill_name:
        _error("skill name cannot be empty")

    source_dir = SKILLS_ROOT / skill_name
    optimized_dir = OPTIMIZED_ROOT / skill_name

    if not source_dir.exists():
        _error(f"source skill not found: {source_dir}")

    if not optimized_dir.exists():
        optimized_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source_dir, optimized_dir)

    path_hash = hashlib.md5(str(source_dir.resolve()).encode("utf-8")).hexdigest()[:8]
    cache_dir = CACHE_ROOT / f"{skill_name}_{path_hash}"
    cache_dir.mkdir(parents=True, exist_ok=True)

    return SkillTarget(
        name=skill_name,
        source_dir=source_dir,
        optimized_dir=optimized_dir,
        active_dir=optimized_dir,
        cache_dir=cache_dir,
    )


def _is_text_file(path: pathlib.Path) -> bool:
    return path.suffix.lower() in ALLOWED_EXTENSIONS


def load_skill_files(skill_dir: pathlib.Path) -> dict[str, str]:
    """
    Load the full skill tree recursively.
    Returns {relative_path: content}, ordered with SKILL.md first, then other files.
    """
    if not skill_dir.exists():
        _error(f"skill directory not found: {skill_dir}")

    files: list[pathlib.Path] = []
    for path in skill_dir.rglob("*"):
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            continue
        if not _is_text_file(path):
            continue
        files.append(path)

    if not files:
        _error(f"no supported skill files found in {skill_dir}")

    ordered = sorted(
        files,
        key=lambda path: (
            0 if path.relative_to(skill_dir).as_posix() == "SKILL.md" else 1,
            path.relative_to(skill_dir).as_posix(),
        ),
    )

    loaded: dict[str, str] = {}
    for path in ordered:
        rel = path.relative_to(skill_dir).as_posix()
        try:
            loaded[rel] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue

    if not loaded:
        _error(f"skill files in {skill_dir} are not UTF-8 text")
    return loaded


def get_system_prompt(files: dict[str, str]) -> str:
    parts = []
    for name, content in files.items():
        parts.append(f"# File: {name}\n\n{content}")
    full = "\n\n---\n\n".join(parts)
    if len(full) > SKILL_PROMPT_LIMIT:
        full = full[:SKILL_PROMPT_LIMIT] + "\n\n[... truncated ...]"
    return full


def get_skill_description(files: dict[str, str]) -> str:
    skill_md = files.get("SKILL.md", "")
    if skill_md.startswith("---"):
        end = skill_md.find("---", 3)
        if end != -1:
            frontmatter = skill_md[3:end]
            lines = frontmatter.splitlines()
            in_desc = False
            desc_lines = []
            for line in lines:
                if line.strip().startswith("description:"):
                    in_desc = True
                    after = line.split("description:", 1)[1].strip().lstrip("|").strip()
                    if after:
                        desc_lines.append(after)
                elif in_desc:
                    if line and line[0] in (" ", "\t"):
                        desc_lines.append(line.strip())
                    else:
                        break
            if desc_lines:
                return " ".join(desc_lines)
    for content in files.values():
        text = content.strip()
        if text:
            return text[:500]
    return "A reusable coding skill"


def _strip_code_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines:
            lines = lines[1:]
        while lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _chat(
    client: OpenAI,
    *,
    model: str,
    system_prompt: str | None,
    user_prompt: str,
    max_tokens: int,
    temperature: float,
) -> str:
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_prompt})

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    return response.choices[0].message.content or ""


def _write_json(path: pathlib.Path, payload: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Test-case generation (one-time setup)
# ---------------------------------------------------------------------------

_GENERATE_PROMPT = """\
You are setting up an automated evaluation system for a reusable coding skill.
Given the skill definition below, generate exactly {n} diverse, realistic test cases.

Each test case is a user message that this skill is designed to handle.
Requirements:
- Cover different aspects and difficulty levels (easy / medium / hard)
- Be concrete and specific (not vague)
- Be realistic - things a real user would actually ask
- Vary in length and complexity

SKILL DESCRIPTION:
{description}

SKILL SYSTEM PROMPT (excerpt):
{system_prompt_excerpt}

Return ONLY a valid JSON array. Each element is an object with:
  "user_message"       : the user's input (string)
  "expected_behavior"  : one sentence describing what a good response does (string)
  "difficulty"         : "easy" | "medium" | "hard"

No markdown, no explanation - raw JSON only."""


def generate_test_cases(target: SkillTarget, force: bool = False) -> list[dict]:
    tests_path = target.cache_dir / "test_cases.json"

    if tests_path.exists() and not force:
        with tests_path.open(encoding="utf-8") as f:
            tests = json.load(f)
        print(f"Loaded {len(tests)} cached test cases from {tests_path}")
        return tests

    print(f"Generating {N_TEST_CASES} test cases for skill: {target.name}")
    files = load_skill_files(target.active_dir)
    description = get_skill_description(files)
    system_prompt = get_system_prompt(files)
    client = _make_client()

    prompt = _GENERATE_PROMPT.format(
        n=N_TEST_CASES,
        description=description[:1000],
        system_prompt_excerpt=system_prompt[:4000],
    )
    raw = _chat(
        client,
        model=JUDGE_MODEL,
        system_prompt=None,
        user_prompt=prompt,
        max_tokens=2048,
        temperature=0.2,
    )
    tests = json.loads(_strip_code_fences(raw))
    _write_json(tests_path, tests)
    _write_json(
        target.cache_dir / "metadata.json",
        {
            "skill_name": target.name,
            "source_dir": str(target.source_dir),
            "optimized_dir": str(target.optimized_dir),
            "cache_dir": str(target.cache_dir),
            "judge_model": JUDGE_MODEL,
            "eval_model": EVAL_MODEL,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
    )

    print(f"Saved {len(tests)} test cases to {tests_path}")
    return tests


# ---------------------------------------------------------------------------
# Evaluation (DO NOT CHANGE - fixed metric)
# ---------------------------------------------------------------------------

_JUDGE_PROMPT = """\
You are an objective evaluator scoring an AI assistant's response.

SKILL BEING TESTED (system prompt, excerpt):
{system_prompt}

USER MESSAGE:
{user_message}

EXPECTED BEHAVIOR:
{expected}

AI RESPONSE:
{response}

Score 0-10:
  0-2  Completely fails, ignores instructions, or wrong
  3-4  Partial attempt with major gaps
  5-6  Acceptable but notable issues
  7-8  Good, meets most expectations
  9-10 Excellent, fully meets or exceeds expectations

Criteria: correctness, adherence to skill instructions, helpfulness, appropriate length.

Respond ONLY with valid JSON: {{"score": <number 0-10>, "reason": "<one short sentence>"}}"""


def _run_skill(client: OpenAI, system_prompt: str, user_message: str) -> str:
    return _chat(
        client,
        model=EVAL_MODEL,
        system_prompt=system_prompt,
        user_prompt=user_message,
        max_tokens=MAX_RESPONSE_TOKENS,
        temperature=0.2,
    )


def _judge(
    client: OpenAI,
    system_prompt: str,
    user_message: str,
    response: str,
    expected: str,
) -> tuple[float, str]:
    prompt = _JUDGE_PROMPT.format(
        system_prompt=system_prompt[:2000],
        user_message=user_message,
        expected=expected,
        response=response[:2000],
    )
    raw = _chat(
        client,
        model=JUDGE_MODEL,
        system_prompt=None,
        user_prompt=prompt,
        max_tokens=MAX_JUDGE_TOKENS,
        temperature=0.0,
    )
    parsed = json.loads(_strip_code_fences(raw))
    score = min(10.0, max(0.0, float(parsed["score"])))
    reason = parsed.get("reason", "")
    return score, reason


def evaluate_skill(target: SkillTarget) -> dict:
    files = load_skill_files(target.active_dir)
    system_prompt = get_system_prompt(files)

    tests_path = target.cache_dir / "test_cases.json"
    if not tests_path.exists():
        _error("no test cases found. Run with --setup first.")
    with tests_path.open(encoding="utf-8") as f:
        test_cases = json.load(f)

    print(f"Skill name   : {target.name}")
    print(f"Source dir   : {target.source_dir}")
    print(f"Active dir   : {target.active_dir}")
    print(f"Cache dir    : {target.cache_dir}")
    print(f"Skill files  : {list(files.keys())}")
    print(f"Test cases   : {len(test_cases)}")
    print()

    client = _make_client()
    t0 = time.time()
    scores: list[float] = []
    case_results: list[dict] = []
    errors = 0

    for i, tc in enumerate(test_cases):
        user_message = tc["user_message"]
        expected = tc.get("expected_behavior", "")
        print(f"[{i+1:2d}/{len(test_cases)}] ", end="", flush=True)
        try:
            response = _run_skill(client, system_prompt, user_message)
            score, reason = _judge(client, system_prompt, user_message, response, expected)
            scores.append(score)
            case_results.append(
                {
                    "user_message": user_message,
                    "expected_behavior": expected,
                    "difficulty": tc.get("difficulty", ""),
                    "response": response,
                    "score": score,
                    "reason": reason,
                }
            )
            preview = user_message[:55].replace("\n", " ")
            print(f"[{score:4.1f}] {preview!r}  -> {reason}")
        except Exception as exc:
            errors += 1
            scores.append(0.0)
            case_results.append(
                {
                    "user_message": user_message,
                    "expected_behavior": expected,
                    "difficulty": tc.get("difficulty", ""),
                    "response": "",
                    "score": 0.0,
                    "reason": f"ERROR: {exc}",
                }
            )
            print(f"[ERR] {exc}")

    elapsed = time.time() - t0
    avg = sum(scores) / len(scores) if scores else 0.0

    metrics = {
        "skill_score": avg,
        "num_test_cases": len(test_cases),
        "eval_seconds": elapsed,
        "errors": errors,
        "scores": scores,
        "skill_files": list(files.keys()),
        "case_results": case_results,
    }
    _write_json(target.cache_dir / "last_eval.json", metrics)
    return metrics


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Evaluate skill quality for autoresearch-style optimization"
    )
    parser.add_argument(
        "skill_name",
        help="Skill name under skills/<skill_name> (or a path inside skills/ or skill-optimize/)",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Generate test cases (one-time setup before first evaluation)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force regeneration of test cases even if they already exist",
    )
    args = parser.parse_args()

    target = resolve_skill_target(args.skill_name)

    if args.setup or args.force:
        generate_test_cases(target, force=args.force)
        if args.setup and not args.force:
            print("\nSetup complete. Run without --setup to evaluate the skill.")
            sys.exit(0)

    metrics = evaluate_skill(target)

    print()
    print("---")
    print(f"skill_score:      {metrics['skill_score']:.6f}")
    print(f"num_test_cases:   {metrics['num_test_cases']}")
    print(f"eval_seconds:     {metrics['eval_seconds']:.1f}")
    print(f"errors:           {metrics['errors']}")
    print(f"skill_files:      {', '.join(metrics['skill_files'])}")
