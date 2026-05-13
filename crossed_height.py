from __future__ import annotations

from dataclasses import dataclass

from crossed_maze import json_nodes_by_id, model_link_graph


@dataclass(frozen=True)
class HeightPlanOptions:
    clearance_levels: int = 1
    bridge_thickness_levels: int = 1
    timeout_ms: int | None = None
    strategy: str = "staged"
    max_height_limit: int | None = None

    @property
    def gap_levels(self) -> int:
        return self.clearance_levels + self.bridge_thickness_levels


def load_z3():
    try:
        import z3
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Z3 is required; install z3-solver in the active Python environment"
        ) from exc
    return z3


def plan_heights(model: dict[str, object], options: HeightPlanOptions) -> dict[str, object]:
    if options.clearance_levels < 1:
        raise ValueError("clearance_levels must be at least 1")
    if options.bridge_thickness_levels < 1:
        raise ValueError("bridge_thickness_levels must be at least 1")
    if options.strategy not in {"optimize", "min-max", "staged"}:
        raise ValueError(f"Unsupported height planning strategy: {options.strategy}")

    nodes = model.get("nodes")
    if not isinstance(nodes, list):
        raise ValueError("Model is missing a nodes list")
    nodes_by_id = json_nodes_by_id(nodes)
    node_ids = [str(node["id"]) for node in nodes if isinstance(node, dict)]

    graph = model_link_graph(model, nodes_by_id)
    links = model.get("links")
    if not isinstance(links, list):
        raise ValueError("Model is missing a links list")
    edges = [(str(link["from"]), str(link["to"])) for link in links if isinstance(link, dict)]

    crossings = model.get("crossings")
    if not isinstance(crossings, list):
        raise ValueError("Model is missing a crossings list")

    if options.strategy == "min-max":
        z3 = load_z3()
        planned_heights = solve_min_max_height(
            z3, node_ids, edges, crossings, options
        )
        solver_info = {"strategy": "min-max", "secondary_optimization": "not-run"}
        return height_plan_json(
            model, graph, edges, crossings, planned_heights, options, solver_info
        )

    if options.strategy == "staged":
        dp_warning = None
        if crossings:
            try:
                planned_heights = optimize_tree_heights(
                    node_ids,
                    edges,
                    crossings,
                    options,
                    options.gap_levels,
                )
                solver_info = {
                    "strategy": "staged",
                    "max_height_bound": options.gap_levels,
                    "primary_planning": "tree-dp-at-gap",
                    "secondary_optimization": "tree-dp-optimized",
                }
                return height_plan_json(
                    model, graph, edges, crossings, planned_heights, options, solver_info
                )
            except RuntimeError as exc:
                dp_warning = f"tree DP at gap failed: {exc}; falling back to SMT"
        else:
            dp_warning = "tree DP at gap skipped: model has no crossings"

        z3 = load_z3()
        planned_heights = solve_min_max_height(
            z3, node_ids, edges, crossings, options
        )
        max_height_bound = max(planned_heights.values(), default=0)
        try:
            planned_heights = optimize_heights(
                z3,
                node_ids,
                edges,
                crossings,
                options,
                max_height_bound=max_height_bound,
            )
            solver_info = {
                "strategy": "staged",
                "max_height_bound": max_height_bound,
                "secondary_optimization": "optimized",
            }
            if dp_warning is not None:
                solver_info["warning"] = dp_warning
        except RuntimeError as exc:
            try:
                planned_heights = optimize_tree_heights(
                    node_ids,
                    edges,
                    crossings,
                    options,
                    max_height_bound,
                )
                solver_info = {
                    "strategy": "staged",
                    "max_height_bound": max_height_bound,
                    "secondary_optimization": "tree-dp-optimized",
                    "z3_secondary_optimization": f"failed: {exc}",
                }
                if dp_warning is not None:
                    solver_info["warning"] = dp_warning
            except RuntimeError as fallback_exc:
                solver_info = {
                    "strategy": "staged",
                    "max_height_bound": max_height_bound,
                    "secondary_optimization": f"fallback: {exc}",
                    "tree_dp_fallback": f"unavailable: {fallback_exc}",
                }
                if dp_warning is not None:
                    solver_info["warning"] = dp_warning
        return height_plan_json(
            model, graph, edges, crossings, planned_heights, options, solver_info
        )

    z3 = load_z3()
    planned_heights = optimize_heights(z3, node_ids, edges, crossings, options)
    solver_info = {"strategy": "optimize", "secondary_optimization": "optimized"}
    return height_plan_json(
        model, graph, edges, crossings, planned_heights, options, solver_info
    )


def optimize_heights(
    z3,
    node_ids: list[str],
    edges: list[tuple[str, str]],
    crossings: list[object],
    options: HeightPlanOptions,
    max_height_bound: int | None = None,
) -> dict[str, int]:
    heights = {node_id: z3.Int(f"h_{index}") for index, node_id in enumerate(node_ids)}
    max_height = z3.Int("max_height")
    optimizer = z3.Optimize()
    optimizer.set(priority="lex")
    if options.timeout_ms is not None:
        optimizer.set(timeout=options.timeout_ms)

    for height in heights.values():
        optimizer.add(height >= 0)
        optimizer.add(max_height >= height)
        if max_height_bound is not None:
            optimizer.add(height <= max_height_bound)
    optimizer.add(max_height >= 0)

    edge_steps = []
    for index, (left, right) in enumerate(edges):
        step = z3.Int(f"step_{index}")
        optimizer.add(step >= 0)
        optimizer.add(step <= 1)
        optimizer.add(step >= heights[left] - heights[right])
        optimizer.add(step >= heights[right] - heights[left])
        edge_steps.append(step)

    for crossing in crossings:
        if not isinstance(crossing, dict):
            raise ValueError("Model contains a non-object crossing")
        over = crossing.get("over_node")
        under = crossing.get("under_node")
        if not isinstance(over, str) or not isinstance(under, str):
            raise ValueError(f"Invalid crossing node references: {crossing!r}")
        if over not in heights or under not in heights:
            raise ValueError(f"Crossing references an unknown node: {over!r}, {under!r}")
        optimizer.add(heights[over] - heights[under] >= options.gap_levels)

    total_step = z3.Sum(edge_steps) if edge_steps else z3.IntVal(0)
    total_height = z3.Sum(list(heights.values())) if heights else z3.IntVal(0)
    if max_height_bound is None:
        optimizer.minimize(max_height)
    optimizer.minimize(total_step)
    optimizer.minimize(total_height)

    result = optimizer.check()
    if result != z3.sat:
        raise RuntimeError(f"Height planning failed: {result}")

    solution = optimizer.model()
    return {
        node_id: solution.evaluate(heights[node_id], model_completion=True).as_long()
        for node_id in node_ids
    }


def optimize_tree_heights(
    node_ids: list[str],
    edges: list[tuple[str, str]],
    crossings: list[object],
    options: HeightPlanOptions,
    max_height: int,
) -> dict[str, int]:
    if max_height != options.gap_levels:
        raise RuntimeError("tree DP requires max height to equal the crossing gap")

    fixed_heights = crossing_fixed_heights(
        node_ids, crossings, options.gap_levels, max_height
    )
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

    children = {node_id: [] for node_id in node_ids}
    for node, node_parent in parent.items():
        if node_parent is not None:
            children[node_parent].append(node)

    domains = {}
    for node_id in node_ids:
        fixed_height = fixed_heights.get(node_id)
        domains[node_id] = (
            [fixed_height] if fixed_height is not None else list(range(max_height + 1))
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
    crossings: list[object],
    gap: int,
    max_height: int,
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
        if not isinstance(crossing, dict):
            raise RuntimeError("Model contains a non-object crossing")
        over = crossing.get("over_node")
        under = crossing.get("under_node")
        if not isinstance(over, str) or not isinstance(under, str):
            raise RuntimeError(f"Invalid crossing node references: {crossing!r}")
        fix_height(over, max_height)
        fix_height(under, max_height - gap)

    return fixed_heights


def solve_min_max_height(
    z3,
    node_ids: list[str],
    edges: list[tuple[str, str]],
    crossings: list[object],
    options: HeightPlanOptions,
) -> dict[str, int]:
    max_limit = options.max_height_limit
    if max_limit is None:
        max_limit = max(options.gap_levels, len(node_ids))
    if max_limit < 0:
        raise ValueError("max_height_limit must be non-negative")

    for max_height in range(max_limit + 1):
        solver = z3.SolverFor("QF_LIA")
        if options.timeout_ms is not None:
            solver.set(timeout=options.timeout_ms)
        heights = {
            node_id: z3.Int(f"h_{index}") for index, node_id in enumerate(node_ids)
        }
        add_hard_constraints(z3, solver, heights, edges, crossings, options, max_height)
        result = solver.check()
        if result == z3.sat:
            solution = solver.model()
            return {
                node_id: solution.evaluate(heights[node_id], model_completion=True).as_long()
                for node_id in node_ids
            }
        if result == z3.unknown:
            raise RuntimeError(f"Height planning failed at max height {max_height}: unknown")
    raise RuntimeError(f"Height planning failed up to max height {max_limit}")


def add_hard_constraints(
    z3,
    solver,
    heights: dict[str, object],
    edges: list[tuple[str, str]],
    crossings: list[object],
    options: HeightPlanOptions,
    max_height: int | None,
) -> None:
    for height in heights.values():
        solver.add(height >= 0)
        if max_height is not None:
            solver.add(height <= max_height)

    for left, right in edges:
        solver.add(heights[left] - heights[right] <= 1)
        solver.add(heights[right] - heights[left] <= 1)

    for crossing in crossings:
        if not isinstance(crossing, dict):
            raise ValueError("Model contains a non-object crossing")
        over = crossing.get("over_node")
        under = crossing.get("under_node")
        if not isinstance(over, str) or not isinstance(under, str):
            raise ValueError(f"Invalid crossing node references: {crossing!r}")
        if over not in heights or under not in heights:
            raise ValueError(f"Crossing references an unknown node: {over!r}, {under!r}")
        solver.add(heights[over] - heights[under] >= options.gap_levels)


def height_plan_json(
    model: dict[str, object],
    graph: dict[str, list[str]],
    edges: list[tuple[str, str]],
    crossings: list[object],
    heights: dict[str, int],
    options: HeightPlanOptions,
    solver_info: dict[str, object],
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
        if not isinstance(crossing, dict):
            continue
        over = str(crossing["over_node"])
        under = str(crossing["under_node"])
        crossing_heights.append(
            {
                "cell": crossing["cell"],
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
            "strategy": options.strategy,
        },
        "solver": solver_info,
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
            "graph_nodes": len(graph),
        },
    }
