# Copyright 2026 Cisco Systems, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Healthcare benchmark adapters for MAS-Lab.

The package translates published benchmark tasks into MAS-Lab dataset items.
It does not execute those benchmarks, reproduce published scores, or decide
clinical correctness.
"""

from mas.library.healthcare_eval.medagentbench import (
    SCORING,
    TaskError,
    adapt_task,
    adapt_tasks,
    load_tasks,
    write_dataset,
)

__all__ = [
    "SCORING",
    "TaskError",
    "adapt_task",
    "adapt_tasks",
    "load_tasks",
    "write_dataset",
]
