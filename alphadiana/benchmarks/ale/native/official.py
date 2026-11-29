"""Source identity of the reviewed official ALE package, not a vendored implementation."""

import hashlib
import importlib.util
from pathlib import Path

FILES = {
    "__init__.py": "b0068a6ae1ab49398a8ef3929fdb7ea73ac972d0fa22c50b4499c3207552e397",
    "code_language.py": "9fc0aa3b534ac3eccff20ce6f1d92fed9103e5bb666aca2deb38c8c665db4b30",
    "constants.py": "48ea5f2eda252d130b0dd153dce4383998f9ccea6cee65241a6091187412de53",
    "data.py": "f2f0b6920d1991c8e6294e2867e94d9c37e9eed349c54dc98119668696370abb",
    "error.py": "535e8bf978f37c38d1645fe71755e4e4bfe7dd5a9a64ae4e6fca1e6a76b5a8f3",
    "judge_command_profiles.py": "5b20e2ee452e1803f79e6090d3d2efe18809354ee2114b7a4ef734213068e606",
    "result.py": "b2e8c65b1fcdc9622f3a217f0f2ee98c5c961793631d7a701ad77ab87c9898d7",
    "schemas.py": "e2771b8853a6418f059b74e2620d1100c4eae81142ae02587d6dd6aefce97825",
    "session.py": "3aa874c9904255a22e9943ab1ed346528024f1a4c15edd3ffe006e5563192944",
    "start.py": "458cd2b7ab6db33c3e03a1744d8a94037b7ae29b77f72c18acd97172eb227b72",
    "tool_wrappers/__init__.py": "4162088a4bf96ef83f7eceb281bc74ebcc51ab71e50b40c666a0e80b4b5a346f",
    "tool_wrappers/case_runner.py": "93a9d653f77f1ce37665703edec4a2f9ae8d29002bfe8a7e4bd2da45ec000816",
    "tool_wrappers/code_runner.py": "2c20eb86fb5225106453b07725c5fc53f49b02672d6a6d63d96dc334d5c9e861",
    "tool_wrappers/input_generation.py": "58ca4b38d46398527d8aa31181e7ec37bc36cde74a188c2c250c6e312b018fb1",
    "tool_wrappers/local_visualization.py": "543282528d07efcd362a54d15dbef49be710ec4636ac1f9ed334f4b5f1c3c849",
    "tool_wrappers/reusable_container_pool.py": "59d30789da2a7f031ae894952d4841fbcf559839634b33dc0ce0dca4eded81af",
    "utils.py": "7974ca2816750d617f872e58dc7a0b974a4c9cf043a5752ffdbb1a31532e9879",
}


def verify_official():
    spec = importlib.util.find_spec("ale_bench")
    if spec is None or spec.origin is None:
        raise RuntimeError("Native ALE requires the pinned ale-bench extra")
    root = Path(spec.origin).parent
    actual = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*.py")
    }
    if actual != FILES:
        raise RuntimeError(
            "Installed ALE source differs from the reviewed native profile"
        )
