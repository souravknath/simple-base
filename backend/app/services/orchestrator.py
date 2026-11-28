import asyncio
import logging
import socket
import time
from dataclasses import dataclass

import docker
from docker.errors import DockerException, NotFound

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

MANAGED_LABEL_KEY = "managed_by"
MANAGED_LABEL_VALUE = "browserstack_clone"


@dataclass
class ContainerInfo:
    container_id: str
    container_name: str
    container_ip: str
    ws_port: int = 6080
    cdp_port: int = 9222


class DockerOrchestrator:
    def __init__(self) -> None:
        self._client: docker.DockerClient | None = None

    def _get_client(self) -> docker.DockerClient:
        if self._client is None:
            self._client = docker.from_env()
        return self._client

    def _ensure_network(self, client: docker.DockerClient) -> None:
        try:
            client.networks.get(settings.docker_browser_network)
        except NotFound:
            client.networks.create(settings.docker_browser_network, driver="bridge")

    def _wait_for_port(self, host: str, port: int, timeout: float = 20.0) -> None:
        end = time.monotonic() + timeout
        last_err: Exception | None = None
        while time.monotonic() < end:
            try:
                with socket.create_connection((host, port), timeout=1.0):
                    return
            except OSError as exc:
                last_err = exc
                time.sleep(0.35)
        raise TimeoutError(
            f"Container at {host}:{port} did not become ready within {timeout}s ({last_err})"
        )

    def _start_sync(
        self,
        session_id: str,
        docker_image: str,
        start_url: str,
        width: int,
        height: int,
        user_agent: str | None = None,
        extra_labels: dict[str, str] | None = None,
    ) -> ContainerInfo:
        client = self._get_client()
        self._ensure_network(client)

        container_name = f"bs-session-{session_id[:12]}"
        env = {
            "SCREEN_WIDTH": str(width),
            "SCREEN_HEIGHT": str(height),
            "START_URL": start_url,
        }
        if user_agent:
            env["USER_AGENT"] = user_agent

        labels = {
            MANAGED_LABEL_KEY: MANAGED_LABEL_VALUE,
            "session_id": session_id,
            **(extra_labels or {}),
        }

        container = client.containers.run(
            image=docker_image,
            name=container_name,
            detach=True,
            network=settings.docker_browser_network,
            environment=env,
            labels=labels,
            mem_limit="3g",
            nano_cpus=2_000_000_000,
            shm_size="1g",
            pids_limit=1024,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            extra_hosts={"host.docker.internal": "host-gateway"},
        )

        try:
            container.reload()
            networks = container.attrs.get("NetworkSettings", {}).get("Networks", {})
            net_info = networks.get(settings.docker_browser_network) or next(
                iter(networks.values()), {}
            )
            container_ip = net_info.get("IPAddress") or container_name
            self._wait_for_port(container_ip, 6080, timeout=20.0)
            return ContainerInfo(
                container_id=container.id,
                container_name=container_name,
                container_ip=container_ip,
                ws_port=6080,
                cdp_port=9222,
            )
        except Exception:
            try:
                container.remove(force=True)
            except DockerException:
                pass
            raise

    async def start_session_container(
        self,
        session_id: str,
        docker_image: str,
        start_url: str,
        width: int,
        height: int,
        user_agent: str | None = None,
        extra_labels: dict[str, str] | None = None,
    ) -> ContainerInfo:
        return await asyncio.to_thread(
            self._start_sync,
            session_id,
            docker_image,
            start_url,
            width,
            height,
            user_agent,
            extra_labels,
        )

    def _resize_sync(self, container_id: str, width: int, height: int) -> None:
        client = self._get_client()
        container = client.containers.get(container_id)
        exit_code, output = container.exec_run(
            ["/usr/local/bin/resize.sh", str(width), str(height)]
        )
        if exit_code != 0:
            raise RuntimeError(f"Resize failed (exit={exit_code}): {output.decode(errors='ignore')}")

    async def resize_session(self, container_id: str, width: int, height: int) -> None:
        await asyncio.to_thread(self._resize_sync, container_id, width, height)

    def _screenshot_sync(self, container_id: str) -> bytes:
        client = self._get_client()
        container = client.containers.get(container_id)
        exit_code, output = container.exec_run(["/usr/local/bin/screenshot.sh"])
        if exit_code != 0 or not output:
            raise RuntimeError(f"Screenshot failed (exit={exit_code})")
        return output

    async def capture_screenshot(self, container_id: str) -> bytes:
        return await asyncio.to_thread(self._screenshot_sync, container_id)

    def _start_recording_sync(self, container_id: str) -> None:
        client = self._get_client()
        container = client.containers.get(container_id)
        exit_code, output = container.exec_run(["/usr/local/bin/record-start.sh"])
        if exit_code != 0:
            raise RuntimeError(
                f"Start recording failed (exit={exit_code}): {output.decode(errors='ignore')}"
            )

    async def start_recording(self, container_id: str) -> None:
        await asyncio.to_thread(self._start_recording_sync, container_id)

    def _stop_recording_sync(self, container_id: str) -> bytes:
        client = self._get_client()
        container = client.containers.get(container_id)
        exit_code, output = container.exec_run(["/usr/local/bin/record-stop.sh"])
        if exit_code != 0 or not output:
            raise RuntimeError(f"Stop recording failed (exit={exit_code})")
        return output

    async def stop_recording(self, container_id: str) -> bytes:
        return await asyncio.to_thread(self._stop_recording_sync, container_id)

    def _stop_sync(self, container_id: str) -> None:
        client = self._get_client()
        try:
            container = client.containers.get(container_id)
            container.remove(force=True)
        except NotFound:
            return
        except DockerException as exc:
            logger.warning("Failed removing container %s: %s", container_id, exc)

    async def stop_session_container(self, container_id: str) -> None:
        await asyncio.to_thread(self._stop_sync, container_id)

    def _list_managed_sync(self) -> list[tuple[str, str | None, bool]]:
        client = self._get_client()
        containers = client.containers.list(
            all=True,
            filters={"label": f"{MANAGED_LABEL_KEY}={MANAGED_LABEL_VALUE}"},
        )
        return [
            (c.id, c.labels.get("session_id"), c.labels.get("warm_pool") == "true")
            for c in containers
        ]

    async def list_managed_containers(self) -> list[tuple[str, str | None, bool]]:
        return await asyncio.to_thread(self._list_managed_sync)


orchestrator = DockerOrchestrator()


def get_orchestrator() -> DockerOrchestrator:
    return orchestrator
