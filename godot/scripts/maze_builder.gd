class_name MazeBuilder
extends Node3D

const PlanCoordinates = preload("res://scripts/plan_coordinates.gd")

const CHAMFER_EPSILON := 0.001

var maze_material := StandardMaterial3D.new()
var base_material := StandardMaterial3D.new()
var solution_material := StandardMaterial3D.new()
var show_solution := false
@export var create_collision_shapes := false
@export var maze_chunk_cell_span := 16
@export var visual_chamfer_boxes := true
@export var visual_chamfer_radius := 0.18


func _init() -> void:
	maze_material.albedo_color = Color(0.86, 0.83, 0.74)
	maze_material.roughness = 0.92
	base_material.albedo_color = Color(0.46, 0.51, 0.56)
	base_material.roughness = 0.95
	solution_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	solution_material.albedo_color = Color(1.0, 0.02, 0.0)
	solution_material.emission_enabled = true
	solution_material.emission = Color(1.0, 0.02, 0.0)
	solution_material.emission_energy_multiplier = 0.2
	solution_material.roughness = 0.45


func build(plan: Dictionary) -> void:
	for child in get_children():
		child.queue_free()
	var maze_root := Node3D.new()
	maze_root.name = "MazeBody"
	add_child(maze_root)
	var maze_primitives: Array = plan.get("maze_primitives", [])
	var chamfer_contexts := _box_chamfer_contexts(maze_primitives)
	_add_maze_chunks(maze_root, maze_primitives, chamfer_contexts, plan)
	if show_solution:
		var solution_root := Node3D.new()
		solution_root.name = "SolutionRibbon"
		add_child(solution_root)
		for primitive in plan.get("solution_primitives", []):
			match primitive["type"]:
				"ribbon_box":
					solution_root.add_child(_ribbon_box(primitive))
				"ribbon_segment":
					solution_root.add_child(_ribbon_segment(primitive))


func _add_maze_chunks(
	maze_root: Node3D,
	maze_primitives: Array,
	chamfer_contexts: Dictionary,
	plan: Dictionary
) -> void:
	var chunk_width: float = _plan_cell_size(plan) * max(1, maze_chunk_cell_span)
	var chunks := {}
	for index in range(maze_primitives.size()):
		var primitive: Dictionary = maze_primitives[index]
		var chunk_name := _maze_chunk_name(primitive, chunk_width)
		if not chunks.has(chunk_name):
			chunks[chunk_name] = {
				"material": _maze_primitive_material(primitive),
				"triangles": [],
			}
		var triangles: Array[Vector3] = _maze_primitive_triangles(
			primitive,
			chamfer_contexts.get(index, {})
		)
		chunks[chunk_name]["triangles"].append_array(triangles)

	var chunk_names := chunks.keys()
	chunk_names.sort()
	for chunk_name in chunk_names:
		maze_root.add_child(_maze_chunk_node(chunk_name, chunks[chunk_name]))


func _plan_cell_size(plan: Dictionary) -> float:
	var parameters: Dictionary = plan.get("parameters", plan.get("options", {}))
	return float(parameters.get("cell_size", 8.0))


func _maze_chunk_name(primitive: Dictionary, chunk_width: float) -> String:
	if primitive.get("kind", "") == "base_plate":
		return "base"
	var bounds := _maze_primitive_bounds(primitive)
	var center_x := (bounds.x + bounds.y) / 2.0
	var center_y := (bounds.z + bounds.w) / 2.0
	return "%s_%d_%d" % [
		_maze_primitive_material_key(primitive),
		floori(center_x / chunk_width),
		floori(center_y / chunk_width),
	]


func _maze_primitive_bounds(primitive: Dictionary) -> Vector4:
	match primitive["type"]:
		"box":
			return Vector4(
				float(primitive["min_x"]),
				float(primitive["max_x"]),
				float(primitive["min_y"]),
				float(primitive["max_y"])
			)
		"sloped_segment":
			return _stair_bounds(primitive)
	return Vector4.ZERO


func _maze_primitive_material_key(primitive: Dictionary) -> String:
	return "base" if primitive.get("kind", "") == "base_plate" else "maze"


func _maze_primitive_material(primitive: Dictionary) -> Material:
	return base_material if _maze_primitive_material_key(primitive) == "base" else maze_material


func _maze_primitive_triangles(
	primitive: Dictionary,
	chamfer_context: Dictionary
) -> Array[Vector3]:
	match primitive["type"]:
		"box":
			if _box_uses_chamfer_mesh(chamfer_context):
				return _chamfered_box_triangles(primitive, chamfer_context)
			return _box_triangles(primitive)
		"sloped_segment":
			return _sloped_segment_triangles(
				PlanCoordinates.point2(primitive["start"]),
				PlanCoordinates.point2(primitive["end"]),
				float(primitive["width"]),
				float(primitive["bottom_start"]),
				float(primitive["bottom_end"]),
				float(primitive["top"])
			)
	return []


func _maze_chunk_node(chunk_name: String, chunk: Dictionary) -> Node3D:
	var triangles: Array = chunk["triangles"]
	var mesh_instance := MeshInstance3D.new()
	mesh_instance.name = "MazeChunk_%s" % chunk_name
	mesh_instance.mesh = _mesh_from_triangles(triangles)
	mesh_instance.material_override = chunk["material"]
	if not create_collision_shapes:
		return mesh_instance
	var body := StaticBody3D.new()
	body.name = mesh_instance.name
	body.add_child(mesh_instance)
	var collision := CollisionShape3D.new()
	var shape := ConcavePolygonShape3D.new()
	shape.set_faces(PackedVector3Array(triangles))
	collision.shape = shape
	body.add_child(collision)
	return body


func _box_uses_chamfer_mesh(chamfer_context: Dictionary) -> bool:
	if chamfer_context.is_empty():
		return false
	for key in ["left", "right", "min_y", "max_y", "cut_min_min", "cut_max_min", "cut_max_max", "cut_min_max"]:
		if bool(chamfer_context.get(key, false)):
			return true
	return false


func _box_chamfer_contexts(primitives: Array) -> Dictionary:
	var entries := []
	var left_edges := {}
	var right_edges := {}
	var min_y_edges := {}
	var max_y_edges := {}
	var stair_left_edges := {}
	var stair_right_edges := {}
	var stair_min_y_edges := {}
	var stair_max_y_edges := {}
	var corners := {
		"min_min": {},
		"max_min": {},
		"max_max": {},
		"min_max": {},
	}
	for index in range(primitives.size()):
		var primitive: Dictionary = primitives[index]
		if primitive.get("type", "") == "sloped_segment":
			_add_stair_edges(primitive, stair_left_edges, stair_right_edges, stair_min_y_edges, stair_max_y_edges)
		if not _box_can_chamfer(primitive):
			continue
		var entry := {
			"index": index,
			"min_x": float(primitive["min_x"]),
			"max_x": float(primitive["max_x"]),
			"min_y": float(primitive["min_y"]),
			"max_y": float(primitive["max_y"]),
			"bottom": float(primitive["bottom"]),
			"top": float(primitive["top"]),
		}
		entries.append(entry)
		var top := float(entry["top"])
		_add_edge_interval(left_edges, _edge_key(top, float(entry["min_x"])), float(entry["min_y"]), float(entry["max_y"]))
		_add_edge_interval(right_edges, _edge_key(top, float(entry["max_x"])), float(entry["min_y"]), float(entry["max_y"]))
		_add_edge_interval(min_y_edges, _edge_key(top, float(entry["min_y"])), float(entry["min_x"]), float(entry["max_x"]))
		_add_edge_interval(max_y_edges, _edge_key(top, float(entry["max_y"])), float(entry["min_x"]), float(entry["max_x"]))
		corners["min_min"][_corner_key(top, float(entry["min_x"]), float(entry["min_y"]))] = true
		corners["max_min"][_corner_key(top, float(entry["max_x"]), float(entry["min_y"]))] = true
		corners["max_max"][_corner_key(top, float(entry["max_x"]), float(entry["max_y"]))] = true
		corners["min_max"][_corner_key(top, float(entry["min_x"]), float(entry["max_y"]))] = true

	var contexts := {}
	for entry in entries:
		var radius := _box_chamfer_radius(entry)
		if radius <= 0.0:
			continue
		var top := float(entry["top"])
		var bottom := float(entry["bottom"])
		var min_x := float(entry["min_x"])
		var max_x := float(entry["max_x"])
		var min_y := float(entry["min_y"])
		var max_y := float(entry["max_y"])
		var level_edges := {
			"left": right_edges.get(_edge_key(top, min_x), []),
			"right": left_edges.get(_edge_key(top, max_x), []),
			"min_y": max_y_edges.get(_edge_key(top, min_y), []),
			"max_y": min_y_edges.get(_edge_key(top, max_y), []),
		}
		var edge_ranges := {
			"left": Vector2(min_y, max_y),
			"right": Vector2(min_y, max_y),
			"min_y": Vector2(min_x, max_x),
			"max_y": Vector2(min_x, max_x),
		}
		var stair_edges := {
			"left": stair_right_edges.get(_side_key(min_x), []),
			"right": stair_left_edges.get(_side_key(max_x), []),
			"min_y": stair_max_y_edges.get(_side_key(min_y), []),
			"max_y": stair_min_y_edges.get(_side_key(max_y), []),
		}
		var neighbor_specs := {
			"left": [["min_y", min_x, minf(min_x + radius, max_x)], ["max_y", min_x, minf(min_x + radius, max_x)]],
			"right": [["min_y", maxf(min_x, max_x - radius), max_x], ["max_y", maxf(min_x, max_x - radius), max_x]],
			"min_y": [["left", min_y, minf(min_y + radius, max_y)], ["right", min_y, minf(min_y + radius, max_y)]],
			"max_y": [["left", maxf(min_y, max_y - radius), max_y], ["right", maxf(min_y, max_y - radius), max_y]],
		}
		var level_blocks := {}
		var context := {"radius": radius}
		for side in ["left", "right", "min_y", "max_y"]:
			var edge_range: Vector2 = edge_ranges[side]
			var level_blocked := _has_covering_interval(level_edges[side], edge_range.x, edge_range.y)
			var level_neighbor := false
			for neighbor_spec in neighbor_specs[side]:
				if _has_interval_overlap(level_edges[neighbor_spec[0]], float(neighbor_spec[1]), float(neighbor_spec[2])):
					level_neighbor = true
					break
			level_blocks[side] = level_blocked
			context[side] = not level_blocked and not _has_stair_blocking_box_edge(
				stair_edges[side],
				edge_range.x,
				edge_range.y,
				bottom,
				top,
				level_neighbor
			)
		for corner_spec in [
			["min_min", "left", "min_y", "max_max", Vector2(min_x, min_y)],
			["max_min", "right", "min_y", "min_max", Vector2(max_x, min_y)],
			["max_max", "right", "max_y", "min_min", Vector2(max_x, max_y)],
			["min_max", "left", "max_y", "max_min", Vector2(min_x, max_y)],
		]:
			var point: Vector2 = corner_spec[4]
			context["cut_%s" % corner_spec[0]] = (
				bool(level_blocks[corner_spec[1]])
				and bool(level_blocks[corner_spec[2]])
				and not corners[corner_spec[3]].has(_corner_key(top, point.x, point.y))
			)
		_assert_corner_cuts_follow_edge_flags(context)
		contexts[int(entry["index"])] = context
	return contexts


func _box_can_chamfer(primitive: Dictionary) -> bool:
	if not visual_chamfer_boxes or visual_chamfer_radius <= 0.0:
		return false
	if primitive.get("type", "") != "box" or primitive.get("kind", "") == "base_plate":
		return false
	return true


func _box_chamfer_radius(box: Dictionary) -> float:
	var width := float(box["max_x"]) - float(box["min_x"])
	var depth := float(box["max_y"]) - float(box["min_y"])
	var height := float(box["top"]) - float(box["bottom"])
	var radius := minf(visual_chamfer_radius, width * 0.45)
	radius = minf(radius, depth * 0.45)
	return minf(radius, height * 0.45)


func _add_edge_interval(edges: Dictionary, key: String, start: float, end: float) -> void:
	if not edges.has(key):
		edges[key] = []
	edges[key].append(Vector2(start, end))


func _add_stair_edges(
	primitive: Dictionary,
	left_edges: Dictionary,
	right_edges: Dictionary,
	min_y_edges: Dictionary,
	max_y_edges: Dictionary
) -> void:
	var bounds := _stair_bounds(primitive)
	var top := float(primitive["top"])
	_add_stair_edge(left_edges, _side_key(bounds.x), bounds.z, bounds.w, top, _max_stair_bottom(primitive, Vector2(bounds.x, bounds.z), Vector2(bounds.x, bounds.w)))
	_add_stair_edge(right_edges, _side_key(bounds.y), bounds.z, bounds.w, top, _max_stair_bottom(primitive, Vector2(bounds.y, bounds.z), Vector2(bounds.y, bounds.w)))
	_add_stair_edge(min_y_edges, _side_key(bounds.z), bounds.x, bounds.y, top, _max_stair_bottom(primitive, Vector2(bounds.x, bounds.z), Vector2(bounds.y, bounds.z)))
	_add_stair_edge(max_y_edges, _side_key(bounds.w), bounds.x, bounds.y, top, _max_stair_bottom(primitive, Vector2(bounds.x, bounds.w), Vector2(bounds.y, bounds.w)))


func _stair_bounds(primitive: Dictionary) -> Vector4:
	var start := PlanCoordinates.point2(primitive["start"])
	var end := PlanCoordinates.point2(primitive["end"])
	var offsets := _segment_offsets(start, end, float(primitive["width"]))
	var a := start + offsets
	var b := end + offsets
	var c := end - offsets
	var d := start - offsets
	return Vector4(
		minf(minf(a.x, b.x), minf(c.x, d.x)),
		maxf(maxf(a.x, b.x), maxf(c.x, d.x)),
		minf(minf(a.y, b.y), minf(c.y, d.y)),
		maxf(maxf(a.y, b.y), maxf(c.y, d.y))
	)


func _max_stair_bottom(primitive: Dictionary, a: Vector2, b: Vector2) -> float:
	return maxf(_stair_bottom_height(primitive, a), _stair_bottom_height(primitive, b))


func _stair_bottom_height(primitive: Dictionary, point: Vector2) -> float:
	var start := PlanCoordinates.point2(primitive["start"])
	var end := PlanCoordinates.point2(primitive["end"])
	var segment := end - start
	var length_squared := segment.length_squared()
	if length_squared <= CHAMFER_EPSILON:
		return float(primitive["bottom_start"])
	var t := clampf((point - start).dot(segment) / length_squared, 0.0, 1.0)
	return lerpf(float(primitive["bottom_start"]), float(primitive["bottom_end"]), t)


func _add_stair_edge(edges: Dictionary, key: String, start: float, end: float, top: float, bottom: float) -> void:
	if not edges.has(key):
		edges[key] = []
	edges[key].append(Vector4(start, end, bottom, top))


func _has_stair_blocking_box_edge(
	records: Array,
	start: float,
	end: float,
	box_bottom: float,
	box_top: float,
	box_has_level_neighbor: bool
) -> bool:
	var intervals := []
	for record in records:
		var stair_bottom := float(record.z)
		var stair_top := float(record.w)
		var box_top_on_stair_side := box_top >= stair_bottom - CHAMFER_EPSILON and box_top <= stair_top + CHAMFER_EPSILON
		var stair_top_on_box_side := stair_top >= box_bottom - CHAMFER_EPSILON and stair_top <= box_top + CHAMFER_EPSILON
		var downward_stair_blocks := stair_top_on_box_side and not box_has_level_neighbor
		if box_top_on_stair_side or downward_stair_blocks:
			intervals.append(Vector2(record.x, record.y))
	return _has_covering_interval(intervals, start, end)


func _has_covering_interval(intervals: Array, start: float, end: float) -> bool:
	var cursor := start
	var sorted_intervals := intervals.duplicate()
	sorted_intervals.sort_custom(func(a: Vector2, b: Vector2) -> bool: return a.x < b.x)
	for interval in sorted_intervals:
		var interval_start := float(interval.x)
		var interval_end := float(interval.y)
		if interval_end <= cursor + CHAMFER_EPSILON:
			continue
		if interval_start > cursor + CHAMFER_EPSILON:
			return false
		cursor = maxf(cursor, interval_end)
		if cursor >= end - CHAMFER_EPSILON:
			return true
	return false


func _has_interval_overlap(intervals: Array, start: float, end: float) -> bool:
	for interval in intervals:
		if float(interval.x) < end - CHAMFER_EPSILON and float(interval.y) > start + CHAMFER_EPSILON:
			return true
	return false


func _edge_key(height: float, coordinate: float) -> String:
	return "%s:%s" % [_coordinate_key(height), _coordinate_key(coordinate)]


func _side_key(coordinate: float) -> String:
	return str(_coordinate_key(coordinate))


func _corner_key(height: float, x: float, y: float) -> String:
	return "%s:%s:%s" % [_coordinate_key(height), _coordinate_key(x), _coordinate_key(y)]


func _coordinate_key(value: float) -> int:
	return int(round(value / CHAMFER_EPSILON))


func _assert_corner_cuts_follow_edge_flags(context: Dictionary) -> void:
	assert(not bool(context["cut_min_min"]) or (not bool(context["left"]) and not bool(context["min_y"])))
	assert(not bool(context["cut_max_min"]) or (not bool(context["right"]) and not bool(context["min_y"])))
	assert(not bool(context["cut_max_max"]) or (not bool(context["right"]) and not bool(context["max_y"])))
	assert(not bool(context["cut_min_max"]) or (not bool(context["left"]) and not bool(context["max_y"])))


func _box_triangles(primitive: Dictionary) -> Array[Vector3]:
	var min_x := float(primitive["min_x"])
	var max_x := float(primitive["max_x"])
	var min_y := float(primitive["min_y"])
	var max_y := float(primitive["max_y"])
	var bottom := float(primitive["bottom"])
	var top := float(primitive["top"])
	var p000 := Vector3(min_x, min_y, bottom)
	var p100 := Vector3(max_x, min_y, bottom)
	var p110 := Vector3(max_x, max_y, bottom)
	var p010 := Vector3(min_x, max_y, bottom)
	var p001 := Vector3(min_x, min_y, top)
	var p101 := Vector3(max_x, min_y, top)
	var p111 := Vector3(max_x, max_y, top)
	var p011 := Vector3(min_x, max_y, top)
	var triangles: Array[Vector3] = []
	_append_oriented_quad(triangles, p001, p101, p111, p011, Vector3.UP)
	_append_oriented_quad(triangles, p000, p010, p110, p100, Vector3.DOWN)
	_append_oriented_quad(triangles, p000, p001, p011, p010, Vector3.LEFT)
	_append_oriented_quad(triangles, p100, p110, p111, p101, Vector3.RIGHT)
	_append_oriented_quad(triangles, p000, p100, p101, p001, Vector3.BACK)
	_append_oriented_quad(triangles, p010, p011, p111, p110, Vector3.FORWARD)
	return triangles


func _chamfered_box_triangles(primitive: Dictionary, chamfer_context: Dictionary) -> Array[Vector3]:
	var min_x := float(primitive["min_x"])
	var max_x := float(primitive["max_x"])
	var min_y := float(primitive["min_y"])
	var max_y := float(primitive["max_y"])
	var bottom := float(primitive["bottom"])
	var radius := float(chamfer_context["radius"])
	var xs := _unique_sorted_values([min_x, min_x + radius, max_x - radius, max_x])
	var ys := _unique_sorted_values([min_y, min_y + radius, max_y - radius, max_y])
	var triangles: Array[Vector3] = []
	var boundary_edges := {}
	for xi in range(xs.size() - 1):
		for yi in range(ys.size() - 1):
			var p00 := Vector2(float(xs[xi]), float(ys[yi]))
			var p10 := Vector2(float(xs[xi + 1]), float(ys[yi]))
			var p11 := Vector2(float(xs[xi + 1]), float(ys[yi + 1]))
			var p01 := Vector2(float(xs[xi]), float(ys[yi + 1]))
			match _corner_cut_for_cell(p00, p10, p11, p01, primitive, chamfer_context):
				"min_min":
					_add_chamfered_box_triangle_edges(triangles, boundary_edges, [p10, p11, p01], primitive, chamfer_context, bottom, [0, 1])
					_add_corner_cut_cap(triangles, p00, p10, p01, primitive, chamfer_context)
				"max_min":
					_add_chamfered_box_triangle_edges(triangles, boundary_edges, [p00, p11, p01], primitive, chamfer_context, bottom, [1, 2])
					_add_corner_cut_cap(triangles, p10, p00, p11, primitive, chamfer_context)
				"max_max":
					_add_chamfered_box_triangle_edges(triangles, boundary_edges, [p00, p10, p01], primitive, chamfer_context, bottom, [0, 2])
					_add_corner_cut_cap(triangles, p11, p10, p01, primitive, chamfer_context)
				"min_max":
					_add_chamfered_box_triangle_edges(triangles, boundary_edges, [p00, p10, p11], primitive, chamfer_context, bottom, [0, 1])
					_add_corner_cut_cap(triangles, p01, p00, p11, primitive, chamfer_context)
				_:
					_add_chamfered_box_quad(triangles, boundary_edges, p00, p10, p11, p01, primitive, chamfer_context, bottom)
	for edge in boundary_edges.values():
		if int(edge["count"]) == 1:
			_add_chamfered_box_side(triangles, edge, primitive, chamfer_context, bottom)
	return triangles


func _add_chamfered_box_quad(
	triangles: Array[Vector3],
	boundary_edges: Dictionary,
	p00: Vector2,
	p10: Vector2,
	p11: Vector2,
	p01: Vector2,
	primitive: Dictionary,
	chamfer_context: Dictionary,
	bottom: float
) -> void:
	if _uses_reverse_corner_diagonal(p00, p10, p01, primitive, chamfer_context):
		_add_chamfered_box_triangle(triangles, boundary_edges, [p00, p10, p01], primitive, chamfer_context, bottom)
		_add_chamfered_box_triangle(triangles, boundary_edges, [p10, p11, p01], primitive, chamfer_context, bottom)
	else:
		_add_chamfered_box_triangle(triangles, boundary_edges, [p00, p10, p11], primitive, chamfer_context, bottom)
		_add_chamfered_box_triangle(triangles, boundary_edges, [p00, p11, p01], primitive, chamfer_context, bottom)


func _uses_reverse_corner_diagonal(
	p00: Vector2,
	p10: Vector2,
	p01: Vector2,
	primitive: Dictionary,
	chamfer_context: Dictionary
) -> bool:
	var min_x := float(primitive["min_x"])
	var max_x := float(primitive["max_x"])
	var min_y := float(primitive["min_y"])
	var max_y := float(primitive["max_y"])
	if bool(chamfer_context["right"]) and bool(chamfer_context["min_y"]):
		if _same_coordinate(p10.x, max_x) and _same_coordinate(p10.y, min_y):
			return true
	if bool(chamfer_context["left"]) and bool(chamfer_context["max_y"]):
		if _same_coordinate(p01.x, min_x) and _same_coordinate(p01.y, max_y):
			return true
	return false


func _add_corner_cut_cap(
	triangles: Array[Vector3],
	corner: Vector2,
	edge_a: Vector2,
	edge_b: Vector2,
	primitive: Dictionary,
	chamfer_context: Dictionary
) -> void:
	var shoulder := float(primitive["top"]) - float(chamfer_context["radius"])
	_append_oriented_triangle(
		triangles,
		Vector3(corner.x, corner.y, shoulder),
		_box_surface_point(edge_a, primitive, chamfer_context),
		_box_surface_point(edge_b, primitive, chamfer_context),
		Vector3.UP
	)


func _add_chamfered_box_triangle(
	triangles: Array[Vector3],
	boundary_edges: Dictionary,
	points: Array,
	primitive: Dictionary,
	chamfer_context: Dictionary,
	bottom: float
) -> void:
	_add_chamfered_box_triangle_edges(triangles, boundary_edges, points, primitive, chamfer_context, bottom, [0, 1, 2])


func _add_chamfered_box_triangle_edges(
	triangles: Array[Vector3],
	boundary_edges: Dictionary,
	points: Array,
	primitive: Dictionary,
	chamfer_context: Dictionary,
	bottom: float,
	edge_indexes: Array
) -> void:
	var a: Vector2 = points[0]
	var b: Vector2 = points[1]
	var c: Vector2 = points[2]
	_append_oriented_triangle(
		triangles,
		_box_surface_point(a, primitive, chamfer_context),
		_box_surface_point(b, primitive, chamfer_context),
		_box_surface_point(c, primitive, chamfer_context),
		Vector3.UP
	)
	_append_oriented_triangle(
		triangles,
		Vector3(a.x, a.y, bottom),
		Vector3(c.x, c.y, bottom),
		Vector3(b.x, b.y, bottom),
		Vector3.DOWN
	)
	var centroid := (a + b + c) / 3.0
	for edge_index in edge_indexes:
		match int(edge_index):
			0:
				_register_boundary_edge(boundary_edges, a, b, centroid)
			1:
				_register_boundary_edge(boundary_edges, b, c, centroid)
			2:
				_register_boundary_edge(boundary_edges, c, a, centroid)


func _add_chamfered_box_side(
	triangles: Array[Vector3],
	edge: Dictionary,
	primitive: Dictionary,
	chamfer_context: Dictionary,
	bottom: float
) -> void:
	var a: Vector2 = edge["a"]
	var b: Vector2 = edge["b"]
	var midpoint := (a + b) / 2.0
	var box_center := Vector2(
		(float(primitive["min_x"]) + float(primitive["max_x"])) / 2.0,
		(float(primitive["min_y"]) + float(primitive["max_y"])) / 2.0
	)
	var outward := midpoint - box_center
	if outward.length() <= CHAMFER_EPSILON:
		return
	var expected_normal := Vector3(outward.x, 0.0, -outward.y).normalized()
	var top_a := _box_surface_point(a, primitive, chamfer_context)
	var top_b := _box_surface_point(b, primitive, chamfer_context)
	var bottom_a := Vector3(a.x, a.y, bottom)
	var bottom_b := Vector3(b.x, b.y, bottom)
	_append_oriented_triangle(triangles, top_a, top_b, bottom_b, expected_normal)
	_append_oriented_triangle(triangles, top_a, bottom_b, bottom_a, expected_normal)


func _box_surface_point(point: Vector2, primitive: Dictionary, chamfer_context: Dictionary) -> Vector3:
	return Vector3(point.x, point.y, _box_surface_height(point, primitive, chamfer_context))


func _box_surface_height(point: Vector2, primitive: Dictionary, chamfer_context: Dictionary) -> float:
	var min_x := float(primitive["min_x"])
	var max_x := float(primitive["max_x"])
	var min_y := float(primitive["min_y"])
	var max_y := float(primitive["max_y"])
	var top := float(primitive["top"])
	var radius := float(chamfer_context["radius"])
	var shoulder := top - radius
	var active_heights := []
	if bool(chamfer_context["left"]) and point.x < min_x + radius - CHAMFER_EPSILON:
		active_heights.append(shoulder + clampf((point.x - min_x) / radius, 0.0, 1.0) * radius)
	if bool(chamfer_context["right"]) and point.x > max_x - radius + CHAMFER_EPSILON:
		active_heights.append(shoulder + clampf((max_x - point.x) / radius, 0.0, 1.0) * radius)
	if bool(chamfer_context["min_y"]) and point.y < min_y + radius - CHAMFER_EPSILON:
		active_heights.append(shoulder + clampf((point.y - min_y) / radius, 0.0, 1.0) * radius)
	if bool(chamfer_context["max_y"]) and point.y > max_y - radius + CHAMFER_EPSILON:
		active_heights.append(shoulder + clampf((max_y - point.y) / radius, 0.0, 1.0) * radius)
	if active_heights.is_empty():
		return top
	var height := shoulder
	for active_height in active_heights:
		height = maxf(height, float(active_height))
	return height


func _corner_cut_for_cell(
	p00: Vector2,
	p10: Vector2,
	p11: Vector2,
	p01: Vector2,
	primitive: Dictionary,
	chamfer_context: Dictionary
) -> String:
	var min_x := float(primitive["min_x"])
	var max_x := float(primitive["max_x"])
	var min_y := float(primitive["min_y"])
	var max_y := float(primitive["max_y"])
	if bool(chamfer_context["cut_min_min"]) and _same_coordinate(p00.x, min_x) and _same_coordinate(p00.y, min_y):
		return "min_min"
	if bool(chamfer_context["cut_max_min"]) and _same_coordinate(p10.x, max_x) and _same_coordinate(p10.y, min_y):
		return "max_min"
	if bool(chamfer_context["cut_max_max"]) and _same_coordinate(p11.x, max_x) and _same_coordinate(p11.y, max_y):
		return "max_max"
	if bool(chamfer_context["cut_min_max"]) and _same_coordinate(p01.x, min_x) and _same_coordinate(p01.y, max_y):
		return "min_max"
	return ""


func _same_coordinate(a: float, b: float) -> bool:
	return absf(a - b) <= CHAMFER_EPSILON


func _register_boundary_edge(edges: Dictionary, a: Vector2, b: Vector2, centroid: Vector2) -> void:
	var key := _boundary_edge_key(a, b)
	if edges.has(key):
		edges[key]["count"] = int(edges[key]["count"]) + 1
	else:
		edges[key] = {"count": 1, "a": a, "b": b, "centroid": centroid}


func _boundary_edge_key(a: Vector2, b: Vector2) -> String:
	var a_key := _point_key(a)
	var b_key := _point_key(b)
	if a_key < b_key:
		return "%s/%s" % [a_key, b_key]
	return "%s/%s" % [b_key, a_key]


func _point_key(point: Vector2) -> String:
	return "%s:%s" % [_coordinate_key(point.x), _coordinate_key(point.y)]


func _unique_sorted_values(values: Array) -> Array:
	values.sort()
	var result := []
	for value in values:
		var number := float(value)
		if result.is_empty() or number - float(result[-1]) > CHAMFER_EPSILON:
			result.append(number)
	return result


func _append_oriented_quad(
	triangles: Array[Vector3],
	a: Vector3,
	b: Vector3,
	c: Vector3,
	d: Vector3,
	expected_normal: Vector3
) -> void:
	_append_oriented_triangle(triangles, a, b, c, expected_normal)
	_append_oriented_triangle(triangles, a, c, d, expected_normal)


func _append_oriented_triangle(
	triangles: Array[Vector3],
	a: Vector3,
	b: Vector3,
	c: Vector3,
	expected_normal: Vector3
) -> void:
	var pa := PlanCoordinates.point3(a)
	var pb := PlanCoordinates.point3(b)
	var pc := PlanCoordinates.point3(c)
	var normal := (pc - pa).cross(pb - pa).normalized()
	if normal.dot(expected_normal) < 0.0:
		triangles.append_array([pa, pc, pb])
	else:
		triangles.append_array([pa, pb, pc])


func _ribbon_box(primitive: Dictionary) -> MeshInstance3D:
	var center2 := PlanCoordinates.point2(primitive["center"])
	var width := float(primitive["width"])
	var top := float(primitive["top"])
	var thickness := float(primitive["thickness"])
	var min_x := center2.x - width / 2.0
	var max_x := center2.x + width / 2.0
	var min_y := center2.y - width / 2.0
	var max_y := center2.y + width / 2.0
	var size := Vector3(width, max(thickness, 0.02), width)
	var center := PlanCoordinates.point3(
		Vector3((min_x + max_x) / 2.0, (min_y + max_y) / 2.0, top - size.y / 2.0)
	)
	var mesh_instance := MeshInstance3D.new()
	mesh_instance.name = "RibbonBox"
	mesh_instance.position = center
	var mesh := BoxMesh.new()
	mesh.size = size
	mesh_instance.mesh = mesh
	mesh_instance.material_override = solution_material
	return mesh_instance


func _ribbon_segment(primitive: Dictionary) -> MeshInstance3D:
	var thickness: float = maxf(float(primitive["thickness"]), 0.02)
	var triangles := _ribbon_segment_triangles(
		PlanCoordinates.point2(primitive["start"]),
		float(primitive["start_z"]),
		PlanCoordinates.point2(primitive["end"]),
		float(primitive["end_z"]),
		float(primitive["width"]),
		thickness
	)
	var mesh_instance := MeshInstance3D.new()
	mesh_instance.name = "RibbonSegment"
	mesh_instance.mesh = _mesh_from_triangles(triangles)
	mesh_instance.material_override = solution_material
	return mesh_instance


func _sloped_segment_triangles(
	start: Vector2,
	end: Vector2,
	width: float,
	bottom_start: float,
	bottom_end: float,
	top: float
) -> Array[Vector3]:
	var offsets := _segment_offsets(start, end, width)
	var a_top := PlanCoordinates.point3(Vector3(start.x + offsets.x, start.y + offsets.y, top))
	var b_top := PlanCoordinates.point3(Vector3(end.x + offsets.x, end.y + offsets.y, top))
	var c_top := PlanCoordinates.point3(Vector3(end.x - offsets.x, end.y - offsets.y, top))
	var d_top := PlanCoordinates.point3(Vector3(start.x - offsets.x, start.y - offsets.y, top))
	var a_bottom := PlanCoordinates.point3(Vector3(start.x + offsets.x, start.y + offsets.y, bottom_start))
	var b_bottom := PlanCoordinates.point3(Vector3(end.x + offsets.x, end.y + offsets.y, bottom_end))
	var c_bottom := PlanCoordinates.point3(Vector3(end.x - offsets.x, end.y - offsets.y, bottom_end))
	var d_bottom := PlanCoordinates.point3(Vector3(start.x - offsets.x, start.y - offsets.y, bottom_start))
	return _box_like_triangles(a_top, b_top, c_top, d_top, a_bottom, b_bottom, c_bottom, d_bottom)


func _ribbon_segment_triangles(
	start: Vector2,
	start_z: float,
	end: Vector2,
	end_z: float,
	width: float,
	thickness: float
) -> Array[Vector3]:
	var offsets := _segment_offsets(start, end, width)
	var a_top := PlanCoordinates.point3(Vector3(start.x + offsets.x, start.y + offsets.y, start_z))
	var b_top := PlanCoordinates.point3(Vector3(end.x + offsets.x, end.y + offsets.y, end_z))
	var c_top := PlanCoordinates.point3(Vector3(end.x - offsets.x, end.y - offsets.y, end_z))
	var d_top := PlanCoordinates.point3(Vector3(start.x - offsets.x, start.y - offsets.y, start_z))
	var a_bottom := PlanCoordinates.point3(Vector3(start.x + offsets.x, start.y + offsets.y, start_z - thickness))
	var b_bottom := PlanCoordinates.point3(Vector3(end.x + offsets.x, end.y + offsets.y, end_z - thickness))
	var c_bottom := PlanCoordinates.point3(Vector3(end.x - offsets.x, end.y - offsets.y, end_z - thickness))
	var d_bottom := PlanCoordinates.point3(Vector3(start.x - offsets.x, start.y - offsets.y, start_z - thickness))
	return _box_like_triangles(a_top, b_top, c_top, d_top, a_bottom, b_bottom, c_bottom, d_bottom)


func _box_like_triangles(
	a_top: Vector3,
	b_top: Vector3,
	c_top: Vector3,
	d_top: Vector3,
	a_bottom: Vector3,
	b_bottom: Vector3,
	c_bottom: Vector3,
	d_bottom: Vector3
) -> Array[Vector3]:
	return [
		a_top, b_top, c_top, a_top, c_top, d_top,
		a_bottom, c_bottom, b_bottom, a_bottom, d_bottom, c_bottom,
		a_top, a_bottom, b_bottom, a_top, b_bottom, b_top,
		b_top, b_bottom, c_bottom, b_top, c_bottom, c_top,
		c_top, c_bottom, d_bottom, c_top, d_bottom, d_top,
		d_top, d_bottom, a_bottom, d_top, a_bottom, a_top,
	]


func _mesh_from_triangles(triangles: Array) -> ArrayMesh:
	var surface := SurfaceTool.new()
	surface.begin(Mesh.PRIMITIVE_TRIANGLES)
	for index in range(0, triangles.size(), 3):
		var a: Vector3 = triangles[index]
		var b: Vector3 = triangles[index + 1]
		var c: Vector3 = triangles[index + 2]
		var normal: Vector3 = (c - a).cross(b - a).normalized()
		for point in [a, b, c]:
			surface.set_normal(normal)
			surface.add_vertex(point)
	return surface.commit()


func _segment_offsets(start: Vector2, end: Vector2, width: float) -> Vector2:
	var direction := (end - start).normalized()
	var normal := Vector2(-direction.y, direction.x)
	return normal * width / 2.0
