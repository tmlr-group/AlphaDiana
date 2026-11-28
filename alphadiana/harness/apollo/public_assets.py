"""Deliver only public task images through Apollo's ordinary workspace binding."""

from __future__ import annotations

import hashlib
import inspect
import json
from dataclasses import replace

from alphadiana.harness.attachments import (
    attachment_suffix_for_mime,
    iter_binary_attachments,
)

_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
_MAX_BYTES = 32 * 1024 * 1024


def bind_public_images(execution, config, task, output):
    """Clone per-invocation workspaces; never forward benchmark/private metadata."""
    runtimes = {}
    for index, (name, resource) in enumerate(config.runtimes.items()):
        if resource.type == "external":
            resource = replace(
                resource,
                options={
                    **resource.options,
                    "workspace_root": str(
                        output / "workspaces" / f"runtime-{index:04d}"
                    ),
                },
            )
        runtimes[name] = resource
    isolated = replace(config, runtimes=runtimes)
    if not task.attachments:
        return isolated, task.problem, None, []
    if (
        "workspace_binding"
        not in inspect.signature(execution.execute_problem).parameters
    ):
        raise RuntimeError(
            "Public images require an Apollo execute_problem with workspace_binding support"
        )

    from alphaapollo.workflows.workspace_binding import (
        IDENTITY_OPTION,
        WorkflowWorkspaceBinding,
    )

    attachments = dict(task.attachments)
    if any(
        not isinstance(key, str) or not key or len(key) > 256 for key in attachments
    ):
        raise ValueError(
            "Public attachment identifiers must be nonempty strings of at most 256 characters"
        )
    image_keys = {key for key in attachments if not key.endswith("_mime")}
    if not image_keys or len(image_keys) > 32:
        raise ValueError("Apollo public images require 1 to 32 image attachments")
    if set(attachments) != image_keys | {key + "_mime" for key in image_keys}:
        raise ValueError("Each public image requires exactly one MIME entry")
    for key in image_keys:
        if not isinstance(attachments[key], (bytes, bytearray)) or not attachments[key]:
            raise ValueError("Public image payloads must be nonempty bytes")
        mime = attachments[key + "_mime"]
        if isinstance(mime, bytes):
            mime = mime.decode("ascii")
        if not isinstance(mime, str) or mime not in _IMAGE_TYPES:
            raise ValueError("Unsupported public image MIME type")
        attachments[key] = bytes(attachments[key])
        attachments[key + "_mime"] = mime
    if sum(len(attachments[key]) for key in image_keys) > _MAX_BYTES:
        raise ValueError("Public images exceed the 32 MiB per-task limit")
    files = tuple(iter_binary_attachments(attachments))
    manifest = [
        {
            "id": key,
            "path": f"public-assets/image-{index:04d}{attachment_suffix_for_mime(mime)}",
            "mime_type": mime,
            "size_bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
        for index, (key, payload, mime) in enumerate(files)
    ]
    roles = {role.id: role for role in isolated.workflow.roles}
    targets = {
        roles[step.role].target
        for step in isolated.workflow.steps
        if step.kind == "agent"
    }
    if len(targets) != 1:
        raise ValueError("Public image delivery requires exactly one agent runtime")
    name = next(iter(targets))
    resource = isolated.runtimes[name]
    if resource.type != "external" or isolated.environment.type != "none":
        raise ValueError(
            "Public images require an external Apollo runtime with environment none"
        )
    if IDENTITY_OPTION in resource.options:
        raise ValueError(
            "Public image delivery cannot replace a declared workspace binding"
        )
    identity = {"kind": "alphadiana.public-images.v1", "assets": manifest}
    runtimes[name] = replace(
        resource, options={**resource.options, IDENTITY_OPTION: identity}
    )
    isolated = replace(isolated, runtimes=runtimes)

    def prepare(agent_task, workspace):
        directory = workspace / "public-assets"
        if directory.is_symlink():
            raise ValueError("Public image directory must not be a symlink")
        directory.mkdir(mode=0o700, exist_ok=True)
        for item, (_, payload, _) in zip(manifest, files):
            destination = workspace / item["path"]
            if destination.is_symlink():
                raise ValueError("Public image must not be a symlink")
            if destination.exists():
                if (
                    destination.stat().st_size != len(payload)
                    or destination.read_bytes() != payload
                ):
                    raise ValueError("Public image changed between solver invocations")
            else:
                with destination.open("xb") as stream:
                    stream.write(payload)
                destination.chmod(0o400)

    binding = WorkflowWorkspaceBinding(name, identity, prepare)
    problem = task.problem + (
        "\n\nThe public statement images are provided in your workspace. "
        "Inspect them with the read tool before solving. Paths are relative to your workspace. "
        "The following JSON is the public attachment manifest:\n"
        + json.dumps(manifest, ensure_ascii=False, sort_keys=True)
    )
    return isolated, problem, binding, manifest
