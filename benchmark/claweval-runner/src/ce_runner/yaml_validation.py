# Copyright 2026 Alibaba Cloud
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import yaml


class DuplicateKeyError(ValueError):
    pass


class UniqueKeyLoader(yaml.SafeLoader):
    def construct_document(self, node):
        # Validate the original keys before SafeLoader flattens any merges.
        self._validate_node(node, set(), set())
        return super().construct_document(node)

    def _validate_node(self, node, active, validated):
        if isinstance(node, yaml.ScalarNode) or node in validated:
            return
        if node in active:
            raise yaml.constructor.ConstructorError(
                None, None, "recursive YAML alias", node.start_mark
            )
        active.add(node)
        if isinstance(node, yaml.SequenceNode):
            for item in node.value:
                self._validate_node(item, active, validated)
        else:
            first_lines = {}
            for key_node, value_node in node.value:
                if not isinstance(key_node, yaml.ScalarNode) or key_node.tag not in (
                    "tag:yaml.org,2002:str", "tag:yaml.org,2002:value", "tag:yaml.org,2002:merge"
                ):
                    raise yaml.constructor.ConstructorError(
                        "while constructing a mapping", node.start_mark,
                        "expected a string key", key_node.start_mark,
                    )
                # SafeLoader maps '=' to a string and consumes every merge
                # directive as the same key. Quoted '<<' remains a string.
                merge = key_node.tag == "tag:yaml.org,2002:merge"
                key = "<<" if merge else key_node.value
                identity = (merge, key)
                line = key_node.start_mark.line + 1
                if identity in first_lines:
                    raise DuplicateKeyError(
                        f"Duplicate key {key!r} at line {line} "
                        f"(first defined at line {first_lines[identity]})"
                    )
                first_lines[identity] = line
                self._validate_node(value_node, active, validated)
        active.remove(node)
        validated.add(node)

    def construct_object(self, node, deep=False):
        try:
            return super().construct_object(node, deep=deep)
        except (AttributeError, IndexError, KeyError, ValueError) as exc:
            # Explicit scalar tags can bypass PyYAML's implicit syntax checks.
            if not isinstance(node, yaml.ScalarNode):
                raise
            raise yaml.constructor.ConstructorError(
                None, None, f"invalid scalar for {node.tag}", node.start_mark
            ) from exc


def load_yaml_unique(stream):
    try:
        return yaml.load(stream, Loader=UniqueKeyLoader)
    except RecursionError as exc:
        raise yaml.YAMLError("YAML nesting is too deep") from exc
