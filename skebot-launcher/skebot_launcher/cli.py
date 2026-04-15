from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable
from urllib import error, request


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 11434
DEFAULT_TIMEOUT_SECONDS = 30
DEFAULT_BOOTSTRAP_MODEL = "qwen2.5-coder:7b"
DEFAULT_NUM_CTX = 4096
DEFAULT_NUM_PREDICT = 1024
DEFAULT_NUM_BATCH = 1
DEFAULT_NUM_PARALLEL = 1
DEFAULT_KEEP_ALIVE = "30m"
PROFILE_EXTENSION = ".json"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOCKER_COMPOSE_FILE = PROJECT_ROOT / "docker-compose.yml"
DOCKER_COMPOSE_PROJECT_NAME = "skebot"
WARMUP_PROMPT = "Reply with exactly: OK"


class LauncherError(RuntimeError):
    """A user-facing launcher error."""


@dataclass
class AppDirs:
    config_dir: Path
    profiles_dir: Path
    logs_dir: Path


@dataclass
class LaunchProfile:
    ollama_path: str
    model: str
    host: str
    port: int
    num_ctx: int
    num_predict: int
    num_batch: int
    parallel: int


@dataclass
class ResolvedConfig:
    ollama_path: Path
    model: str
    host: str
    port: int
    num_ctx: int
    num_predict: int
    num_batch: int
    parallel: int


@dataclass
class DockerComposeRuntime:
    command: list[str]
    compose_file: Path
    project_name: str
    environment: dict[str, str]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    app_dirs = get_app_dirs()
    ensure_dir(app_dirs.profiles_dir)
    ensure_dir(app_dirs.logs_dir)

    try:
        config = build_config(args, app_dirs)
        maybe_save_profile(args, app_dirs, config)
        run_server(
            config,
            args.timeout,
            app_dirs.logs_dir,
            start_containers=not args.skip_containers,
            skip_gpu_check=args.skip_gpu_check,
        )
    except LauncherError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skebot-launcher",
        description="Interactive launcher for a local Ollama server.",
    )
    parser.add_argument(
        "--ollama",
        help="Explicit path to the ollama binary.",
    )
    parser.add_argument(
        "--llama-server",
        dest="ollama",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--model",
        help=f"Ollama model tag. Defaults to {DEFAULT_BOOTSTRAP_MODEL}.",
    )
    parser.add_argument(
        "--host",
        help=f"Server host. Defaults to {DEFAULT_HOST}.",
    )
    parser.add_argument(
        "--port",
        type=int,
        help=f"Server port. Defaults to {DEFAULT_PORT}.",
    )
    parser.add_argument(
        "--num-ctx",
        type=int,
        help=f"Context length for Ollama model loading. Defaults to {DEFAULT_NUM_CTX}.",
    )
    parser.add_argument(
        "--num-predict",
        type=int,
        help=f"Target max generation length for demo requests. Defaults to {DEFAULT_NUM_PREDICT}.",
    )
    parser.add_argument(
        "--num-batch",
        type=int,
        help=f"Batch size for model loading. Defaults to {DEFAULT_NUM_BATCH}.",
    )
    parser.add_argument(
        "--parallel",
        type=int,
        help=f"Maximum parallel Ollama requests. Defaults to {DEFAULT_NUM_PARALLEL}.",
    )
    parser.add_argument(
        "--profile",
        help="Profile name to load from the launcher config directory.",
    )
    parser.add_argument(
        "--save-profile",
        help="Profile name to save after configuration is resolved.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="Seconds to wait until the HTTP endpoint becomes ready.",
    )
    parser.add_argument(
        "--skip-containers",
        action="store_true",
        help="Start only Ollama and skip Docker companion containers.",
    )
    parser.add_argument(
        "--skip-gpu-check",
        action="store_true",
        help="Skip the post-warmup check that requires the model to be loaded as 100%% GPU.",
    )
    return parser


def build_config(args: argparse.Namespace, app_dirs: AppDirs) -> ResolvedConfig:
    interactive = sys.stdin.isatty()
    selected_profile = choose_profile(args, app_dirs, interactive)

    ollama_path = resolve_ollama_path(
        explicit_path=args.ollama,
        profile_path=selected_profile.ollama_path if selected_profile else None,
        interactive=interactive,
    )
    model = resolve_model_name(
        explicit_model=args.model,
        profile_model=selected_profile.model if selected_profile else None,
        interactive=interactive,
    )
    host = resolve_host(args.host, selected_profile.host if selected_profile else None, interactive)
    port = resolve_port(
        args.port,
        selected_profile.port if selected_profile else None,
        host,
        interactive,
    )
    num_ctx = resolve_positive_int(
        explicit_value=args.num_ctx,
        profile_value=selected_profile.num_ctx if selected_profile else None,
        interactive=interactive,
        prompt_text="Context length",
        default_value=DEFAULT_NUM_CTX,
    )
    num_predict = resolve_positive_int(
        explicit_value=args.num_predict,
        profile_value=selected_profile.num_predict if selected_profile else None,
        interactive=interactive,
        prompt_text="num_predict",
        default_value=DEFAULT_NUM_PREDICT,
    )
    num_batch = resolve_positive_int(
        explicit_value=args.num_batch,
        profile_value=selected_profile.num_batch if selected_profile else None,
        interactive=interactive,
        prompt_text="num_batch",
        default_value=DEFAULT_NUM_BATCH,
    )
    parallel = resolve_positive_int(
        explicit_value=args.parallel,
        profile_value=selected_profile.parallel if selected_profile else None,
        interactive=interactive,
        prompt_text="parallel",
        default_value=DEFAULT_NUM_PARALLEL,
    )

    return ResolvedConfig(
        ollama_path=ollama_path,
        model=model,
        host=host,
        port=port,
        num_ctx=num_ctx,
        num_predict=num_predict,
        num_batch=num_batch,
        parallel=parallel,
    )


def choose_profile(
    args: argparse.Namespace,
    app_dirs: AppDirs,
    interactive: bool,
) -> LaunchProfile | None:
    if not args.profile and (not interactive or has_explicit_configuration_overrides(args)):
        return None

    profiles = load_profiles(app_dirs.profiles_dir)
    if args.profile:
        if args.profile not in profiles:
            available = ", ".join(sorted(profiles)) or "none"
            raise LauncherError(f"profile '{args.profile}' not found. Available: {available}.")
        return profiles[args.profile]

    if not interactive or not profiles:
        return None

    profile_names = sorted(profiles)
    options = ["Create new profile", *profile_names]
    selection = select_option("Select a profile", options, default_index=0)
    if selection == "Create new profile":
        return None
    return profiles[selection]


def has_explicit_configuration_overrides(args: argparse.Namespace) -> bool:
    return any(
        value is not None
        for value in (
            args.ollama,
            args.model,
            args.host,
            args.port,
            args.num_ctx,
            args.num_predict,
            args.num_batch,
            args.parallel,
        )
    )


def maybe_save_profile(args: argparse.Namespace, app_dirs: AppDirs, config: ResolvedConfig) -> None:
    profile_name = args.save_profile
    interactive = sys.stdin.isatty()

    if not profile_name and interactive:
        answer = prompt("Save this configuration as a profile? [y/N]", default="n").strip().lower()
        if answer in {"y", "yes"}:
            profile_name = prompt("Profile name").strip()

    if not profile_name:
        return

    normalized_name = normalize_profile_name(profile_name)
    if not normalized_name:
        raise LauncherError("profile name cannot be empty.")

    profile = LaunchProfile(
        ollama_path=str(config.ollama_path),
        model=config.model,
        host=config.host,
        port=config.port,
        num_ctx=config.num_ctx,
        num_predict=config.num_predict,
        num_batch=config.num_batch,
        parallel=config.parallel,
    )
    profile_path = app_dirs.profiles_dir / f"{normalized_name}{PROFILE_EXTENSION}"
    profile_path.write_text(json.dumps(asdict(profile), indent=2) + "\n", encoding="utf-8")
    print(f"Saved profile '{normalized_name}' to {profile_path}")


def resolve_ollama_path(
    explicit_path: str | None,
    profile_path: str | None,
    interactive: bool,
) -> Path:
    if explicit_path:
        return validate_ollama_binary(explicit_path)

    if profile_path:
        try:
            validated = validate_ollama_binary(profile_path)
        except LauncherError as exc:
            print(f"Stored ollama path is invalid: {exc}", file=sys.stderr)
        else:
            if not interactive:
                return validated
            keep_stored = prompt(
                f"Use profile ollama path? [{validated}] [Y/n]",
                default="y",
            ).strip().lower()
            if keep_stored in {"", "y", "yes"}:
                return validated

    discovered = discover_ollama_candidates()
    if discovered:
        if interactive and len(discovered) > 1:
            options = [str(path) for path in discovered]
            selected = select_option("Select detected ollama binary", options, default_index=0)
            return validate_ollama_binary(selected)
        return validate_ollama_binary(str(discovered[0]))

    if interactive:
        while True:
            manual_path = prompt(
                "Path to ollama (leave empty to retry auto-detect)",
                default="",
            ).strip()
            if manual_path:
                return validate_ollama_binary(manual_path)
            discovered = discover_ollama_candidates()
            if discovered:
                options = [str(path) for path in discovered]
                selected = select_option("Select detected ollama binary", options, default_index=0)
                return validate_ollama_binary(selected)
            print(missing_ollama_instructions(), file=sys.stderr)

    raise LauncherError(missing_ollama_instructions())


def resolve_model_name(
    explicit_model: str | None,
    profile_model: str | None,
    interactive: bool,
) -> str:
    if explicit_model:
        return validate_model_name(explicit_model)

    if profile_model:
        validated = validate_model_name(profile_model)
        if not interactive:
            return validated
        keep_stored = prompt(f"Use profile model? [{validated}] [Y/n]", default="y").strip().lower()
        if keep_stored in {"", "y", "yes"}:
            return validated

    default_model = DEFAULT_BOOTSTRAP_MODEL
    if not interactive:
        return default_model

    model = prompt("Ollama model tag", default=default_model).strip()
    return validate_model_name(model or default_model)


def resolve_host(explicit_host: str | None, profile_host: str | None, interactive: bool) -> str:
    if explicit_host:
        return explicit_host

    default_host = profile_host or DEFAULT_HOST
    if not interactive:
        return default_host
    return prompt("Host", default=default_host).strip() or default_host


def resolve_port(
    explicit_port: int | None,
    profile_port: int | None,
    host: str,
    interactive: bool,
) -> int:
    if explicit_port is not None:
        ensure_port_ready_for_ollama(host, explicit_port)
        return explicit_port

    default_port = profile_port or DEFAULT_PORT
    if not interactive:
        ensure_port_ready_for_ollama(host, default_port)
        return default_port

    while True:
        value = prompt("Port", default=str(default_port)).strip()
        try:
            port = int(value)
        except ValueError:
            print("Port must be an integer.", file=sys.stderr)
            continue

        try:
            ensure_port_ready_for_ollama(host, port)
        except LauncherError as exc:
            print(str(exc), file=sys.stderr)
            continue
        return port


def resolve_positive_int(
    explicit_value: int | None,
    profile_value: int | None,
    interactive: bool,
    prompt_text: str,
    default_value: int,
) -> int:
    if explicit_value is not None:
        return validate_positive_int(prompt_text, explicit_value)

    candidate = profile_value or default_value
    if not interactive:
        return validate_positive_int(prompt_text, candidate)

    while True:
        raw = prompt(prompt_text, default=str(candidate)).strip()
        try:
            value = int(raw)
        except ValueError:
            print(f"{prompt_text} must be an integer.", file=sys.stderr)
            continue

        try:
            return validate_positive_int(prompt_text, value)
        except LauncherError as exc:
            print(str(exc), file=sys.stderr)


def validate_positive_int(label: str, value: int) -> int:
    if value < 1:
        raise LauncherError(f"{label} must be >= 1.")
    return value


def run_server(
    config: ResolvedConfig,
    timeout_seconds: int,
    logs_dir: Path,
    start_containers: bool = True,
    skip_gpu_check: bool = False,
) -> None:
    runtime_host = readiness_probe_host(config.host)
    runtime_url = f"http://{runtime_host}:{config.port}"
    using_existing_server = is_existing_ollama_server(config.host, config.port)

    if using_existing_server:
        print("Using existing Ollama server:")
        print(f"  binary:   {config.ollama_path}")
        print(f"  model:    {config.model}")
        print(f"  listen:   {runtime_url}")
        print(f"  num_ctx:  {config.num_ctx}")
        print(f"  predict:  {config.num_predict}")
        print(f"  batch:    {config.num_batch}")
        print(f"  parallel: {config.parallel}")

        docker_runtime: DockerComposeRuntime | None = None
        try:
            ensure_model_available(config)
            warmup_model(config)
            if not skip_gpu_check:
                ensure_gpu_only_runtime(config)
            if start_containers:
                docker_runtime = start_companion_containers(config)
        except Exception:
            if docker_runtime is not None:
                stop_companion_containers(docker_runtime)
            raise

        if not start_containers:
            print("Existing Ollama server is ready.")
            return

        print("Existing Ollama server and Docker containers are ready. Press Ctrl-C to stop the containers.")
        try:
            wait_until_interrupted()
        except KeyboardInterrupt:
            print("\nStopping skebot...")
            if docker_runtime is not None:
                stop_companion_containers(docker_runtime)
            raise
        return

    log_path = logs_dir / f"ollama-serve-{datetime.now().strftime('%Y%m%d-%H%M%S')}.log"
    command = [str(config.ollama_path), "serve"]
    env = build_ollama_environment(config)

    print("Launching Ollama:")
    print(f"  binary:   {config.ollama_path}")
    print(f"  model:    {config.model}")
    print(f"  listen:   {runtime_url}")
    print(f"  num_ctx:  {config.num_ctx}")
    print(f"  predict:  {config.num_predict}")
    print(f"  batch:    {config.num_batch}")
    print(f"  parallel: {config.parallel}")
    print(f"  log:      {log_path}")

    with log_path.open("a", encoding="utf-8", buffering=1) as log_file:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )
        log_tail: deque[str] = deque(maxlen=20)
        lock = threading.Lock()

        stdout_thread = threading.Thread(
            target=stream_to_log,
            args=(process.stdout, log_file, log_tail, lock, "stdout"),
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=stream_to_log,
            args=(process.stderr, log_file, log_tail, lock, "stderr"),
            daemon=True,
        )
        stdout_thread.start()
        stderr_thread.start()

        docker_runtime: DockerComposeRuntime | None = None
        try:
            wait_for_http_ready(process, config.host, config.port, timeout_seconds, log_tail, lock)
            ensure_model_available(config)
            warmup_model(config)
            if not skip_gpu_check:
                ensure_gpu_only_runtime(config)
            if start_containers:
                docker_runtime = start_companion_containers(config)
        except (Exception, KeyboardInterrupt):
            if docker_runtime is not None:
                stop_companion_containers(docker_runtime)
            stop_process(process)
            stdout_thread.join(timeout=2)
            stderr_thread.join(timeout=2)
            raise

        if start_containers:
            print("Ollama and Docker containers are ready. Press Ctrl-C to stop them.")
        else:
            print("Ollama is ready. Press Ctrl-C to stop it.")

        try:
            exit_code = process.wait()
        except KeyboardInterrupt:
            print("\nStopping skebot...")
            if docker_runtime is not None:
                stop_companion_containers(docker_runtime)
                docker_runtime = None
            stop_process(process)
            process.wait(timeout=5)
            raise
        finally:
            if docker_runtime is not None:
                stop_companion_containers(docker_runtime)
            stdout_thread.join(timeout=2)
            stderr_thread.join(timeout=2)

        if exit_code != 0:
            raise LauncherError(f"Ollama exited with code {exit_code}. See log: {log_path}")


def build_ollama_environment(config: ResolvedConfig) -> dict[str, str]:
    environment = os.environ.copy()
    environment["OLLAMA_HOST"] = ollama_bind_host_env(config)
    environment["OLLAMA_CONTEXT_LENGTH"] = str(config.num_ctx)
    environment["OLLAMA_NUM_PARALLEL"] = str(config.parallel)
    environment["OLLAMA_MAX_LOADED_MODELS"] = "1"
    environment["OLLAMA_KEEP_ALIVE"] = DEFAULT_KEEP_ALIVE
    environment["OLLAMA_NO_CLOUD"] = "1"
    return environment


def build_ollama_client_environment(config: ResolvedConfig) -> dict[str, str]:
    environment = build_ollama_environment(config)
    environment["OLLAMA_HOST"] = ollama_client_host_env(config)
    return environment


def ensure_model_available(config: ResolvedConfig) -> None:
    if model_is_available_via_api(config):
        return

    print(f"Model {config.model} is not installed locally. Pulling it with Ollama...")
    try:
        completed = subprocess.run(
            [str(config.ollama_path), "pull", config.model],
            env=build_ollama_client_environment(config),
            check=False,
        )
    except OSError as exc:
        raise LauncherError(f"failed to run ollama pull: {exc}") from exc

    if completed.returncode != 0:
        raise LauncherError(f"failed to pull model {config.model} with Ollama.")


def model_is_available_via_api(config: ResolvedConfig) -> bool:
    payload = fetch_ollama_tags(config.host, config.port, timeout=5)
    if payload is None:
        return False
    for item in payload.get("models", []):
        if item.get("name") == config.model:
            return True
    return False


def is_existing_ollama_server(host: str, port: int) -> bool:
    return fetch_ollama_tags(host, port, timeout=2) is not None


def fetch_ollama_tags(host: str, port: int, timeout: int) -> dict[str, object] | None:
    probe_host = readiness_probe_host(host)
    url = f"http://{probe_host}:{port}/api/tags"
    try:
        with request.urlopen(url, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (error.URLError, TimeoutError, json.JSONDecodeError):
        return None
    except error.HTTPError:
        return None

    if not isinstance(payload, dict):
        return None
    models = payload.get("models")
    if not isinstance(models, list):
        return None
    return payload


def warmup_model(config: ResolvedConfig) -> None:
    probe_host = readiness_probe_host(config.host)
    url = f"http://{probe_host}:{config.port}/api/generate"
    payload = {
        "model": config.model,
        "prompt": WARMUP_PROMPT,
        "stream": False,
        "keep_alive": DEFAULT_KEEP_ALIVE,
        "options": {
            "num_ctx": config.num_ctx,
            "num_predict": min(config.num_predict, 1),
            "num_batch": config.num_batch,
        },
    }

    print("Warming up selected Ollama model...")
    request_json(url, payload, timeout=180)


def ensure_gpu_only_runtime(config: ResolvedConfig) -> None:
    try:
        completed = subprocess.run(
            [str(config.ollama_path), "ps"],
            env=build_ollama_client_environment(config),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LauncherError(f"failed to inspect loaded Ollama models: {exc}") from exc

    if completed.returncode != 0:
        details = format_completed_process_output(completed)
        raise LauncherError(f"ollama ps failed while validating GPU residency.{details}")

    runtime_line = find_model_runtime_line(completed.stdout, config.model)
    if runtime_line is None:
        raise LauncherError(
            f"model {config.model} is not visible in `ollama ps` after warmup. "
            "Cannot verify that it is fully loaded on GPU."
        )

    if runtime_line["processor"] != "100% GPU":
        raise LauncherError(
            "model is not fully loaded on GPU. "
            f"`ollama ps` reported processor={runtime_line['processor']}. "
            "Pick a smaller model or reduce memory pressure."
        )

    print(f"Verified GPU residency: {config.model} is loaded as {runtime_line['processor']}.")


def find_model_runtime_line(output: str, model: str) -> dict[str, str] | None:
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("NAME"):
            continue
        columns = re.split(r"\s{2,}", stripped)
        if len(columns) < 6:
            continue
        if columns[0] != model:
            continue
        return {
            "name": columns[0],
            "id": columns[1],
            "size": columns[2],
            "processor": columns[3],
            "context": columns[4],
            "until": columns[5],
        }
    return None


def start_companion_containers(config: ResolvedConfig) -> DockerComposeRuntime:
    runtime = build_docker_compose_runtime(config)

    print("Building and launching Docker containers:")
    print(f"  compose: {runtime.compose_file}")
    print(f"  project: {runtime.project_name}")
    print(f"  llm url: {runtime.environment['SKEBOT_LLM_SERVER_URL']}")
    print(f"  model:   {runtime.environment['SKEBOT_OLLAMA_MODEL']}")

    try:
        completed = run_docker_compose(runtime, ["up", "--build", "-d"])
    except OSError as exc:
        raise LauncherError(f"failed to run Docker Compose: {exc}") from exc

    if completed.returncode != 0:
        stop_companion_containers(runtime, quiet=True)
        details = format_completed_process_output(completed)
        hint = docker_permission_hint(completed)
        raise LauncherError(f"failed to start Docker containers.{details}{hint}")

    print("Docker services are running: backend-orchestrator, executor, frontend")
    return runtime


def stop_companion_containers(runtime: DockerComposeRuntime, quiet: bool = False) -> None:
    if not quiet:
        print("Stopping Docker containers...")

    try:
        completed = run_docker_compose(runtime, ["down"])
    except OSError as exc:
        if not quiet:
            print(f"Warning: failed to stop Docker containers: {exc}", file=sys.stderr)
        return

    if completed.returncode != 0 and not quiet:
        details = format_completed_process_output(completed)
        print(f"Warning: failed to stop Docker containers.{details}", file=sys.stderr)


def build_docker_compose_runtime(config: ResolvedConfig) -> DockerComposeRuntime:
    if not DOCKER_COMPOSE_FILE.exists():
        raise LauncherError(f"Docker Compose file not found at {DOCKER_COMPOSE_FILE}.")

    llm_url = container_llm_server_url(config)
    environment = os.environ.copy()
    environment["SKEBOT_LLM_SERVER_URL"] = llm_url
    environment["SKEBOT_OLLAMA_URL"] = llm_url
    environment["SKEBOT_OLLAMA_MODEL"] = config.model
    environment["SKEBOT_OLLAMA_NUM_CTX"] = str(config.num_ctx)
    environment["SKEBOT_OLLAMA_NUM_PREDICT"] = str(config.num_predict)
    environment["SKEBOT_OLLAMA_NUM_BATCH"] = str(config.num_batch)
    environment["SKEBOT_OLLAMA_NUM_PARALLEL"] = str(config.parallel)

    return DockerComposeRuntime(
        command=resolve_docker_compose_command(),
        compose_file=DOCKER_COMPOSE_FILE,
        project_name=DOCKER_COMPOSE_PROJECT_NAME,
        environment=environment,
    )


def resolve_docker_compose_command() -> list[str]:
    docker = shutil.which("docker")
    docker_compose_error: str | None = None

    if docker:
        try:
            completed = subprocess.run(
                [docker, "compose", "version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            docker_compose_error = str(exc)
        else:
            if completed.returncode == 0:
                return [docker, "compose"]
            docker_compose_error = format_completed_process_output(completed).strip()

    docker_compose = shutil.which("docker-compose")
    if docker_compose:
        return [docker_compose]

    detail = f" Docker Compose check failed: {docker_compose_error}" if docker_compose_error else ""
    raise LauncherError(f"Docker Compose is required to start companion containers.{detail}")


def run_docker_compose(
    runtime: DockerComposeRuntime,
    compose_args: list[str],
) -> subprocess.CompletedProcess[str]:
    command = [
        *runtime.command,
        "--project-name",
        runtime.project_name,
        "-f",
        str(runtime.compose_file),
        *compose_args,
    ]
    return subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=runtime.environment,
        capture_output=True,
        text=True,
        check=False,
    )


def container_llm_server_url(config: ResolvedConfig) -> str:
    host = config.host
    if host in {"", "0.0.0.0", "::", "127.0.0.1", "::1", "localhost"}:
        host = "host.docker.internal"
    return f"http://{host}:{config.port}"


def format_completed_process_output(completed: subprocess.CompletedProcess[str]) -> str:
    output_parts = []
    stdout = completed.stdout.strip()
    stderr = completed.stderr.strip()

    if stdout:
        output_parts.append(f"stdout:\n{stdout}")
    if stderr:
        output_parts.append(f"stderr:\n{stderr}")
    if not output_parts:
        output_parts.append(f"exit code {completed.returncode}")

    return "\n" + "\n".join(output_parts)


def docker_permission_hint(completed: subprocess.CompletedProcess[str]) -> str:
    output = "\n".join([completed.stdout, completed.stderr]).lower()
    if "permission denied" not in output or "docker.sock" not in output:
        return ""

    return (
        "\nHint: Docker is installed, but the current user cannot access the Docker daemon socket. "
        "Add the user to the docker group and start a new login session, use rootless Docker, "
        "or run with --skip-containers until Docker permissions are configured."
    )


def wait_for_http_ready(
    process: subprocess.Popen[str],
    host: str,
    port: int,
    timeout_seconds: int,
    log_tail: deque[str],
    lock: threading.Lock,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    probe_host = readiness_probe_host(host)
    endpoints = [
        f"http://{probe_host}:{port}/api/tags",
        f"http://{probe_host}:{port}/v1/models",
        f"http://{probe_host}:{port}/",
    ]

    while time.monotonic() < deadline:
        exit_code = process.poll()
        if exit_code is not None:
            recent_logs = tail_text(log_tail, lock)
            message = f"Ollama exited before becoming ready (code {exit_code})."
            if recent_logs:
                message = f"{message}\nRecent logs:\n{recent_logs}"
            raise LauncherError(message)

        for endpoint in endpoints:
            if endpoint_responds(endpoint):
                return

        time.sleep(1)

    recent_logs = tail_text(log_tail, lock)
    message = f"server did not start responding within {timeout_seconds} seconds."
    if recent_logs:
        message = f"{message}\nRecent logs:\n{recent_logs}"
    raise LauncherError(message)


def endpoint_responds(url: str) -> bool:
    try:
        with request.urlopen(url, timeout=2) as response:
            return 100 <= response.status < 500
    except error.HTTPError as exc:
        return 100 <= exc.code < 500
    except error.URLError:
        return False
    except TimeoutError:
        return False


def request_json(url: str, payload: dict[str, object], timeout: int) -> dict[str, object]:
    encoded = json.dumps(payload).encode("utf-8")
    http_request = request.Request(
        url,
        data=encoded,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(http_request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise LauncherError(f"Ollama request to {url} failed with HTTP {exc.code}: {body}") from exc
    except error.URLError as exc:
        raise LauncherError(f"failed to reach Ollama at {url}: {exc}") from exc
    except TimeoutError as exc:
        raise LauncherError(f"request to {url} timed out.") from exc
    except json.JSONDecodeError as exc:
        raise LauncherError(f"Ollama returned invalid JSON from {url}.") from exc


def readiness_probe_host(host: str) -> str:
    if host in {"0.0.0.0", "::", ""}:
        return "127.0.0.1"
    return host


def ollama_bind_host_env(config: ResolvedConfig) -> str:
    return f"{config.host}:{config.port}"


def ollama_client_host_env(config: ResolvedConfig) -> str:
    return f"{readiness_probe_host(config.host)}:{config.port}"


def stream_to_log(
    stream,
    log_file,
    log_tail: deque[str],
    lock: threading.Lock,
    stream_name: str,
) -> None:
    if stream is None:
        return
    for line in iter(stream.readline, ""):
        formatted = f"[{stream_name}] {line}"
        with lock:
            log_tail.append(formatted.rstrip("\n"))
            log_file.write(formatted)
    stream.close()


def stop_process(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return

    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def tail_text(log_tail: deque[str], lock: threading.Lock) -> str:
    with lock:
        return "\n".join(log_tail)


def wait_until_interrupted() -> None:
    while True:
        time.sleep(3600)


def validate_ollama_binary(path_like: str) -> Path:
    if path_like == "ollama":
        resolved = shutil.which("ollama")
        if resolved:
            path_like = resolved

    path = Path(path_like).expanduser()
    if not path.is_absolute():
        path = path.resolve()

    if not path.exists():
        raise LauncherError(f"ollama not found at {path}.")
    if not path.is_file():
        raise LauncherError(f"{path} is not a file.")
    if os.name != "nt" and not os.access(path, os.X_OK):
        raise LauncherError(f"{path} is not executable.")

    validation_commands = [
        [str(path), "--version"],
        [str(path), "serve", "--help"],
    ]
    last_error: str | None = None

    for command in validation_commands:
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except OSError as exc:
            raise LauncherError(f"failed to execute {path}: {exc}") from exc
        except subprocess.TimeoutExpired:
            last_error = f"{' '.join(command)} timed out"
            continue

        output = "\n".join(filter(None, [completed.stdout, completed.stderr])).lower()
        if "ollama" in output and ("serve" in output or "version" in output):
            return path
        last_error = output.strip() or f"exit code {completed.returncode}"

    raise LauncherError(f"{path} does not look like a working ollama binary ({last_error}).")


def validate_model_name(model: str) -> str:
    normalized = model.strip()
    if not normalized:
        raise LauncherError("model tag cannot be empty.")
    if any(ch.isspace() for ch in normalized):
        raise LauncherError(f"model tag '{normalized}' must not contain spaces.")
    return normalized


def discover_ollama_candidates() -> list[Path]:
    candidates: list[Path] = []
    seen: set[Path] = set()

    names = ["ollama.exe", "ollama"] if os.name == "nt" else ["ollama"]
    for name in names:
        resolved = shutil.which(name)
        if resolved:
            register_candidate(candidates, seen, Path(resolved))

    for candidate in typical_ollama_locations():
        register_candidate(candidates, seen, candidate)

    return candidates


def register_candidate(candidates: list[Path], seen: set[Path], candidate: Path) -> None:
    expanded = candidate.expanduser()
    try:
        resolved = expanded.resolve()
    except OSError:
        return

    if resolved in seen or not resolved.exists() or not resolved.is_file():
        return
    seen.add(resolved)
    candidates.append(resolved)


def typical_ollama_locations() -> Iterable[Path]:
    home = Path.home()
    system = sys.platform

    common = [
        home / ".ollama" / "bin" / "ollama",
        home / "Applications" / "Ollama.app" / "Contents" / "Resources" / "ollama",
    ]

    if system.startswith("linux"):
        return [
            Path("/usr/local/bin/ollama"),
            Path("/usr/bin/ollama"),
            *common,
        ]
    if system == "darwin":
        return [
            Path("/opt/homebrew/bin/ollama"),
            Path("/usr/local/bin/ollama"),
            *common,
        ]

    local_app_data = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
    return [
        local_app_data / "Programs" / "Ollama" / "ollama.exe",
    ]


def load_profiles(profiles_dir: Path) -> dict[str, LaunchProfile]:
    profiles: dict[str, LaunchProfile] = {}
    if not profiles_dir.exists():
        return profiles

    for path in sorted(profiles_dir.glob(f"*{PROFILE_EXTENSION}")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            profile = parse_profile(data)
            if profile is not None:
                profiles[path.stem] = profile
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            print(f"Skipping invalid profile {path}: {exc}", file=sys.stderr)
    return profiles


def parse_profile(data: dict[str, object]) -> LaunchProfile | None:
    if "ollama_path" in data and "model" in data:
        return LaunchProfile(
            ollama_path=str(data["ollama_path"]),
            model=str(data["model"]),
            host=str(data.get("host", DEFAULT_HOST)),
            port=int(data.get("port", DEFAULT_PORT)),
            num_ctx=int(data.get("num_ctx", DEFAULT_NUM_CTX)),
            num_predict=int(data.get("num_predict", DEFAULT_NUM_PREDICT)),
            num_batch=int(data.get("num_batch", DEFAULT_NUM_BATCH)),
            parallel=int(data.get("parallel", DEFAULT_NUM_PARALLEL)),
        )

    legacy_model_path = data.get("model_path")
    if "llama_server_path" in data and legacy_model_path:
        guessed_model = Path(str(legacy_model_path)).stem or DEFAULT_BOOTSTRAP_MODEL
        print(
            "Legacy llama.cpp profile detected; reusing it with default Ollama settings. "
            f"Please confirm the guessed model tag '{guessed_model}'.",
            file=sys.stderr,
        )
        return LaunchProfile(
            ollama_path="ollama",
            model=guessed_model,
            host=str(data.get("host", DEFAULT_HOST)),
            port=int(data.get("port", DEFAULT_PORT)),
            num_ctx=DEFAULT_NUM_CTX,
            num_predict=DEFAULT_NUM_PREDICT,
            num_batch=DEFAULT_NUM_BATCH,
            parallel=DEFAULT_NUM_PARALLEL,
        )

    return None


def normalize_profile_name(name: str) -> str:
    filtered = "".join(ch for ch in name.strip() if ch.isalnum() or ch in {"-", "_"})
    return filtered


def get_app_dirs() -> AppDirs:
    if sys.platform == "darwin":
        config_base = Path.home() / "Library" / "Application Support"
        logs_base = config_base
    elif os.name == "nt":
        config_base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        logs_base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        config_base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        logs_base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))

    app_dir = config_base / "skebot-launcher"
    return AppDirs(
        config_dir=app_dir,
        profiles_dir=app_dir / "profiles",
        logs_dir=logs_base / "skebot-launcher" / "logs",
    )


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def select_option(prompt_text: str, options: list[str], default_index: int = 0) -> str:
    if not options:
        raise LauncherError(f"{prompt_text}: no options available.")

    print(prompt_text)
    for index, option in enumerate(options, start=1):
        marker = " (default)" if index - 1 == default_index else ""
        print(f"  {index}. {option}{marker}")

    while True:
        raw = prompt("Enter number", default=str(default_index + 1)).strip()
        try:
            selected_index = int(raw) - 1
        except ValueError:
            print("Please enter a valid number.", file=sys.stderr)
            continue
        if 0 <= selected_index < len(options):
            return options[selected_index]
        print("Selection is out of range.", file=sys.stderr)


def prompt(message: str, default: str | None = None) -> str:
    suffix = f" [{default}]" if default not in (None, "") else ""
    value = input(f"{message}{suffix}: ")
    if value == "" and default is not None:
        return default
    return value


def ensure_port_ready_for_ollama(host: str, port: int) -> None:
    if not (1 <= port <= 65535):
        raise LauncherError("port must be between 1 and 65535.")

    bind_host = None if host in {"0.0.0.0", "::", ""} else host
    try:
        addrinfo = socket.getaddrinfo(
            bind_host,
            port,
            type=socket.SOCK_STREAM,
            flags=socket.AI_PASSIVE,
        )
    except socket.gaierror as exc:
        raise LauncherError(f"host {host} is invalid: {exc}.") from exc

    last_error: OSError | None = None
    for family, socktype, proto, _, sockaddr in addrinfo:
        with socket.socket(family, socktype, proto) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(sockaddr)
                return
            except OSError as exc:
                last_error = exc

    if is_existing_ollama_server(host, port):
        return

    if last_error is not None:
        raise LauncherError(
            f"port {port} on host {host} is not available: {last_error}. "
            "If this port should be reused, it must already be serving Ollama."
        ) from last_error
    raise LauncherError(f"could not validate port {port} on host {host}.")


def missing_ollama_instructions() -> str:
    return (
        "ollama was not found automatically.\n"
        "Install Ollama, then provide the path to the binary.\n"
        "Typical locations:\n"
        "  Linux:       /usr/local/bin/ollama\n"
        "  macOS:       /opt/homebrew/bin/ollama\n"
        "  Windows:     %LOCALAPPDATA%\\Programs\\Ollama\\ollama.exe\n"
        "You can also pass it explicitly with --ollama /path/to/ollama."
    )


if __name__ == "__main__":
    raise SystemExit(main())
