from __future__ import annotations

from dataclasses import dataclass

from core.crossed_maze import Cell, json_cell_value, json_node_ref, json_nodes_by_id


@dataclass(frozen=True)
class HeightCrossing:
    cell: Cell
    over_node: str
    under_node: str


@dataclass(frozen=True)
class HeightPlanOptions:
    clearance_levels: int = 1
    bridge_thickness_levels: int = 1

    @property
    def gap_levels(self) -> int:
        return self.clearance_levels + self.bridge_thickness_levels


def plan_heights(model: dict[str, object], options: HeightPlanOptions) -> dict[str, object]:
    if options.clearance_levels < 1:
        raise ValueError("clearance_levels must be at least 1")
    if options.bridge_thickness_levels < 1:
        raise ValueError("bridge_thickness_levels must be at least 1")

    nodes = model.get("nodes")
    if not isinstance(nodes, list):
        raise ValueError("Model is missing a nodes list")
    nodes_by_id = json_nodes_by_id(nodes)
    node_ids = list(nodes_by_id)

    links = model.get("links")
    if not isinstance(links, list):
        raise ValueError("Model is missing a links list")
    edges = json_edges(links)

    crossing_values = model.get("crossings")
    if not isinstance(crossing_values, list):
        raise ValueError("Model is missing a crossings list")
    crossings = json_height_crossings(crossing_values)

    planned_heights = optimize_tree_heights(
        node_ids,
        edges,
        crossings,
        options.gap_levels,
    )
    planner_info = {
        "method": "tree-dp-at-gap",
        "optimization": "lexicographic-total-step-then-total-height",
    }
    return height_plan_json(
        model, edges, crossings, planned_heights, options, planner_info
    )


def json_edges(links: list[object]) -> list[tuple[str, str]]:
    edges = []
    seen_edges: set[tuple[str, str]] = set()
    for link in links:
        if not isinstance(link, dict):
            raise ValueError("Model contains a non-object link")
        left = json_node_ref(link, "from")
        right = json_node_ref(link, "to")
        if left == right:
            raise ValueError(f"Self link is not allowed: {left!r}")
        edge = tuple(sorted((left, right)))
        if edge in seen_edges:
            raise ValueError(f"Duplicate link: {left!r}, {right!r}")
        seen_edges.add(edge)
        edges.append((left, right))
    return edges


def json_height_crossings(crossings: list[object]) -> list[HeightCrossing]:
    result = []
    for crossing in crossings:
        if not isinstance(crossing, dict):
            raise ValueError("Model contains a non-object crossing")
        over = crossing.get("over_node")
        under = crossing.get("under_node")
        if not isinstance(over, str) or not isinstance(under, str):
            raise ValueError(f"Invalid crossing node references: {crossing!r}")
        result.append(
            HeightCrossing(
                cell=json_cell_value(crossing.get("cell"), "crossing cell"),
                over_node=over,
                under_node=under,
            )
        )
    return result


def optimize_tree_heights(
    node_ids: list[str],
    edges: list[tuple[str, str]],
    crossings: list[HeightCrossing],
    gap_levels: int,
) -> dict[str, int]:
    fixed_heights = crossing_fixed_heights(node_ids, crossings, gap_levels)
    adjacency = {node_id: [] for node_id in node_ids}
    for left, right in edges:
        if left not in adjacency or right not in adjacency:
            raise RuntimeError(f"Link references an unknown node: {left!r}, {right!r}")
        adjacency[left].append(right)
        adjacency[right].append(left)

    parent: dict[str, str | None] = {}
    roots = []
    order = []
    for root in node_ids:
        if root in parent:
            continue
        roots.append(root)
        parent[root] = None
        stack = [root]
        while stack:
            node = stack.pop()
            order.append(node)
            for neighbor in adjacency[node]:
                if neighbor == parent[node]:
                    continue
                if neighbor in parent:
                    raise RuntimeError("tree DP requires the link graph to be a forest")
                parent[neighbor] = node
                stack.append(neighbor)
    if node_ids and len(roots) != 1:
        raise RuntimeError("tree DP requires the link graph to be connected")

    children = {node_id: [] for node_id in node_ids}
    for node, node_parent in parent.items():
        if node_parent is not None:
            children[node_parent].append(node)

    domains = {}
    for node_id in node_ids:
        fixed_height = fixed_heights.get(node_id)
        domains[node_id] = (
            [fixed_height] if fixed_height is not None else list(range(gap_levels + 1))
        )

    dynamic_costs: dict[str, dict[int, tuple[int, int]]] = {}
    choices: dict[tuple[str, int, str], int] = {}
    for node in reversed(order):
        node_costs = {}
        for node_height in domains[node]:
            cost = (0, node_height)
            feasible = True
            for child in children[node]:
                best_child = None
                best_child_height = None
                for child_height, child_cost in dynamic_costs[child].items():
                    step = abs(node_height - child_height)
                    if step > 1:
                        continue
                    candidate = (child_cost[0] + step, child_cost[1])
                    if best_child is None or candidate < best_child:
                        best_child = candidate
                        best_child_height = child_height
                if best_child is None or best_child_height is None:
                    feasible = False
                    break
                cost = (cost[0] + best_child[0], cost[1] + best_child[1])
                choices[(node, node_height, child)] = best_child_height
            if feasible:
                node_costs[node_height] = cost
        if not node_costs:
            raise RuntimeError(f"No feasible heights for node {node!r}")
        dynamic_costs[node] = node_costs

    result = {}

    for root in roots:
        root_height = min(
            dynamic_costs[root],
            key=lambda height: (*dynamic_costs[root][height], height),
        )
        stack = [(root, root_height)]
        while stack:
            node, node_height = stack.pop()
            result[node] = node_height
            for child in children[node]:
                child_height = choices[(node, node_height, child)]
                stack.append((child, child_height))

    return result


def crossing_fixed_heights(
    node_ids: list[str],
    crossings: list[HeightCrossing],
    gap_levels: int,
) -> dict[str, int]:
    node_id_set = set(node_ids)
    fixed_heights: dict[str, int] = {}

    def fix_height(node_id: str, height: int) -> None:
        if node_id not in node_id_set:
            raise RuntimeError(f"Crossing references an unknown node: {node_id!r}")
        previous = fixed_heights.get(node_id)
        if previous is not None and previous != height:
            raise RuntimeError(
                f"Conflicting fixed heights for node {node_id!r}: {previous}, {height}"
            )
        fixed_heights[node_id] = height

    for crossing in crossings:
        fix_height(crossing.over_node, gap_levels)
        fix_height(crossing.under_node, 0)

    return fixed_heights


def height_plan_json(
    model: dict[str, object],
    edges: list[tuple[str, str]],
    crossings: list[HeightCrossing],
    heights: dict[str, int],
    options: HeightPlanOptions,
    planner_info: dict[str, object],
) -> dict[str, object]:
    link_heights = [
        {
            "from": left,
            "to": right,
            "from_height": heights[left],
            "to_height": heights[right],
            "delta": heights[right] - heights[left],
        }
        for left, right in edges
    ]
    crossing_heights = []
    for crossing in crossings:
        over = crossing.over_node
        under = crossing.under_node
        crossing_heights.append(
            {
                "cell": list(crossing.cell),
                "over_node": over,
                "under_node": under,
                "over_height": heights[over],
                "under_height": heights[under],
                "gap": heights[over] - heights[under],
            }
        )

    return {
        "rows": model["rows"],
        "cols": model["cols"],
        "parameters": {
            "clearance_levels": options.clearance_levels,
            "bridge_thickness_levels": options.bridge_thickness_levels,
            "gap_levels": options.gap_levels,
        },
        "planner": planner_info,
        "objective": {
            "max_height": max(heights.values(), default=0),
            "total_step": sum(abs(heights[left] - heights[right]) for left, right in edges),
            "total_height": sum(heights.values()),
        },
        "heights": heights,
        "links": link_heights,
        "crossings": crossing_heights,
        "counts": {
            "nodes": len(heights),
            "links": len(edges),
            "crossings": len(crossing_heights),
        },
    }
