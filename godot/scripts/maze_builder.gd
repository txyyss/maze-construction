class_name MazeBuilder
extends Node3D

const PlanCoordinates = preload("res://scripts/plan_coordinates.gd")

const CHAMFER_EPSILON := 0.001

var maze_material := StandardMaterial3D.new()
var base_material := StandardMaterial3D.new()
var solution_material := StandardMaterial3D.new()
var show_solution := false
@export var create_collision_shapes := false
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
	var chamfer_contexts := _prism_chamfer_contexts(maze_primitives)
	for index in range(maze_primitives.size()):
		var primitive: Dictionary = maze_primitives[index]
		match primitive["type"]:
			"box":
				maze_root.add_child(_box_node(primitive, chamfer_contexts.get(index, {})))
			"sloped_segment":
				maze_root.add_child(_sloped_segment_node(primitive))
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


func _box_node(primitive: Dictionary, chamfer_context: Dictionary = {}) -> Node3D:
	if _prism_uses_chamfer_mesh(chamfer_context):
		return _chamfered_prism_node(primitive, chamfer_context, "Box_%s" % primitive.get("kind", "maze"))
	var min_x := float(primitive["min_x"])
	var max_x := float(primitive["max_x"])
	var min_y := float(primitive["min_y"])
	var max_y := float(primitive["max_y"])
	var bottom := float(primitive["bottom"])
	var top := float(primitive["top"])
	var size := Vector3(max_x - min_x, top - bottom, max_y - min_y)
	var center := PlanCoordinates.point3(
		Vector3((min_x + max_x) / 2.0, (min_y + max_y) / 2.0, (bottom + top) / 2.0)
	)
	var mesh_instance := MeshInstance3D.new()
	mesh_instance.name = "Box_%s" % primitive.get("kind", "maze")
	mesh_instance.position = center
	var mesh := BoxMesh.new()
	mesh.size = size
	mesh_instance.mesh = mesh
	mesh_instance.material_override = base_material if primitive.get("kind", "") == "base_plate" else maze_material
	if not create_collision_shapes:
		return mesh_instance
	var body := StaticBody3D.new()
	body.name = mesh_instance.name
	body.position = center
	mesh_instance.position = Vector3.ZERO
	body.add_child(mesh_instance)
	var collision := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = size
	collision.shape = shape
	body.add_child(collision)
	return body


func _chamfered_prism_node(primitive: Dictionary, chamfer_context: Dictionary, node_name: String) -> Node3D:
	var triangles := _chamfered_prism_triangles(primitive, chamfer_context)
	var mesh_instance := MeshInstance3D.new()
	mesh_instance.name = node_name
	mesh_instance.mesh = _mesh_from_triangles(triangles)
	mesh_instance.material_override = maze_material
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


func _prism_uses_chamfer_mesh(chamfer_context: Dictionary) -> bool:
	if chamfer_context.is_empty():
		return false
	for key in ["left", "right", "min_y", "max_y", "cut_min_min", "cut_max_min", "cut_max_max", "cut_min_max"]:
		if bool(chamfer_context.get(key, false)):
			return true
	return false


func _prism_chamfer_contexts(primitives: Array) -> Dictionary:
	var entries := []
	var left_edges := {}
	var right_edges := {}
	var min_y_edges := {}
	var max_y_edges := {}
	var corners := {
		"min_min": {},
		"max_min": {},
		"max_max": {},
		"min_max": {},
	}
	for index in range(primitives.size()):
		var primitive: Dictionary = primitives[index]
		if not _prism_blocks_chamfer(primitive):
			continue
		var entry := _prism_chamfer_entry(index, primitive)
		entry["chamferable"] = _prism_can_chamfer(primitive)
		entries.append(entry)
		var top := float(entry["top"])
		var min_x := float(entry["min_x"])
		var max_x := float(entry["max_x"])
		var min_y := float(entry["min_y"])
		var max_y := float(entry["max_y"])
		_add_edge_record(left_edges, _side_key(min_x), min_y, max_y, top, _prism_bottom_height(Vector2(min_x, min_y), primitive), _prism_bottom_height(Vector2(min_x, max_y), primitive))
		_add_edge_record(right_edges, _side_key(max_x), min_y, max_y, top, _prism_bottom_height(Vector2(max_x, min_y), primitive), _prism_bottom_height(Vector2(max_x, max_y), primitive))
		_add_edge_record(min_y_edges, _side_key(min_y), min_x, max_x, top, _prism_bottom_height(Vector2(min_x, min_y), primitive), _prism_bottom_height(Vector2(max_x, min_y), primitive))
		_add_edge_record(max_y_edges, _side_key(max_y), min_x, max_x, top, _prism_bottom_height(Vector2(min_x, max_y), primitive), _prism_bottom_height(Vector2(max_x, max_y), primitive))
		corners["min_min"][_corner_key(top, float(entry["min_x"]), float(entry["min_y"]))] = true
		corners["max_min"][_corner_key(top, float(entry["max_x"]), float(entry["min_y"]))] = true
		corners["max_max"][_corner_key(top, float(entry["max_x"]), float(entry["max_y"]))] = true
		corners["min_max"][_corner_key(top, float(entry["min_x"]), float(entry["max_y"]))] = true

	var contexts := {}
	for entry in entries:
		if not bool(entry["chamferable"]):
			continue
		var radius := _prism_chamfer_radius(entry)
		if radius <= 0.0:
			continue
		var top := float(entry["top"])
		var min_x := float(entry["min_x"])
		var max_x := float(entry["max_x"])
		var min_y := float(entry["min_y"])
		var max_y := float(entry["max_y"])
		var left_records: Array = right_edges.get(_side_key(min_x), [])
		var right_records: Array = left_edges.get(_side_key(max_x), [])
		var min_y_records: Array = max_y_edges.get(_side_key(min_y), [])
		var max_y_records: Array = min_y_edges.get(_side_key(max_y), [])
		var same_left := _has_covering_edge_at_height(left_records, min_y, max_y, top, true)
		var same_right := _has_covering_edge_at_height(right_records, min_y, max_y, top, true)
		var same_min_y := _has_covering_edge_at_height(min_y_records, min_x, max_x, top, true)
		var same_max_y := _has_covering_edge_at_height(max_y_records, min_x, max_x, top, true)
		var chamfer_left := not _has_covering_edge_at_height(left_records, min_y, max_y, top, false)
		var chamfer_right := not _has_covering_edge_at_height(right_records, min_y, max_y, top, false)
		var chamfer_min_y := not _has_covering_edge_at_height(min_y_records, min_x, max_x, top, false)
		var chamfer_max_y := not _has_covering_edge_at_height(max_y_records, min_x, max_x, top, false)
		var context := {
			"radius": radius,
			"bounds_min_x": min_x,
			"bounds_max_x": max_x,
			"bounds_min_y": min_y,
			"bounds_max_y": max_y,
			"top": top,
			"left": chamfer_left,
			"right": chamfer_right,
			"min_y": chamfer_min_y,
			"max_y": chamfer_max_y,
			"cut_min_min": same_left and same_min_y and not corners["max_max"].has(_corner_key(top, min_x, min_y)),
			"cut_max_min": same_right and same_min_y and not corners["min_max"].has(_corner_key(top, max_x, min_y)),
			"cut_max_max": same_right and same_max_y and not corners["min_min"].has(_corner_key(top, max_x, max_y)),
			"cut_min_max": same_left and same_max_y and not corners["max_min"].has(_corner_key(top, min_x, max_y)),
		}
		_assert_corner_cuts_follow_edge_flags(context)
		contexts[int(entry["index"])] = context
	return contexts


func _prism_can_chamfer(primitive: Dictionary) -> bool:
	if not visual_chamfer_boxes or visual_chamfer_radius <= 0.0:
		return false
	var primitive_type := str(primitive.get("type", ""))
	if primitive_type == "box":
		return primitive.get("kind", "") != "base_plate"
	return false


func _prism_blocks_chamfer(primitive: Dictionary) -> bool:
	if not visual_chamfer_boxes or visual_chamfer_radius <= 0.0:
		return false
	var primitive_type := str(primitive.get("type", ""))
	if primitive_type == "box":
		return primitive.get("kind", "") != "base_plate"
	if primitive_type == "sloped_segment":
		return true
	return false


func _prism_chamfer_entry(index: int, primitive: Dictionary) -> Dictionary:
	var bounds := _prism_top_bounds(primitive)
	return {
		"index": index,
		"min_x": bounds.x,
		"max_x": bounds.y,
		"min_y": bounds.z,
		"max_y": bounds.w,
		"bottom": _prism_highest_bottom(primitive),
		"top": float(primitive["top"]),
	}


func _prism_top_bounds(primitive: Dictionary) -> Vector4:
	if primitive.get("type", "") == "box":
		return Vector4(
			float(primitive["min_x"]),
			float(primitive["max_x"]),
			float(primitive["min_y"]),
			float(primitive["max_y"])
		)
	var start := PlanCoordinates.point2(primitive["start"])
	var end := PlanCoordinates.point2(primitive["end"])
	var offsets := _segment_offsets(start, end, float(primitive["width"]))
	var points := [start + offsets, end + offsets, end - offsets, start - offsets]
	var min_x: float = points[0].x
	var max_x: float = points[0].x
	var min_y: float = points[0].y
	var max_y: float = points[0].y
	for point in points:
		min_x = minf(min_x, point.x)
		max_x = maxf(max_x, point.x)
		min_y = minf(min_y, point.y)
		max_y = maxf(max_y, point.y)
	return Vector4(min_x, max_x, min_y, max_y)


func _prism_highest_bottom(primitive: Dictionary) -> float:
	if primitive.get("type", "") == "sloped_segment":
		return maxf(float(primitive["bottom_start"]), float(primitive["bottom_end"]))
	return float(primitive["bottom"])


func _prism_chamfer_radius(prism: Dictionary) -> float:
	var width := float(prism["max_x"]) - float(prism["min_x"])
	var depth := float(prism["max_y"]) - float(prism["min_y"])
	var height := float(prism["top"]) - float(prism["bottom"])
	if width <= CHAMFER_EPSILON or depth <= CHAMFER_EPSILON or height <= CHAMFER_EPSILON:
		return 0.0
	var radius := minf(visual_chamfer_radius, width * 0.45)
	radius = minf(radius, depth * 0.45)
	return minf(radius, height * 0.45)

func _add_edge_record(
	edges: Dictionary,
	key: String,
	start: float,
	end: float,
	top: float,
	bottom_start: float,
	bottom_end: float
) -> void:
	if not edges.has(key):
		edges[key] = []
	edges[key].append({
		"start": start,
		"end": end,
		"top": top,
		"bottom_start": bottom_start,
		"bottom_end": bottom_end,
	})


func _has_covering_edge_at_height(
	records: Array,
	start: float,
	end: float,
	height: float,
	same_top_only: bool
) -> bool:
	var intervals := []
	for record in records:
		if same_top_only and not _same_coordinate(float(record["top"]), height):
			continue
		if height > float(record["top"]) + CHAMFER_EPSILON:
			continue
		intervals.append_array(_edge_record_intervals_at_height(record, start, end, height))
	return _has_covering_interval(intervals, start, end)


func _edge_record_intervals_at_height(record: Dictionary, start: float, end: float, height: float) -> Array:
	var record_start := float(record["start"])
	var record_end := float(record["end"])
	var overlap_start := maxf(start, record_start)
	var overlap_end := minf(end, record_end)
	if overlap_end <= overlap_start + CHAMFER_EPSILON:
		return []
	var bottom_start := float(record["bottom_start"])
	var bottom_end := float(record["bottom_end"])
	if bottom_start <= height + CHAMFER_EPSILON and bottom_end <= height + CHAMFER_EPSILON:
		return [Vector2(overlap_start, overlap_end)]
	if bottom_start > height + CHAMFER_EPSILON and bottom_end > height + CHAMFER_EPSILON:
		return []
	var crossing := _edge_record_bottom_crossing(record_start, record_end, bottom_start, bottom_end, height)
	if bottom_start <= height + CHAMFER_EPSILON:
		var covered_end := minf(overlap_end, crossing)
		return [Vector2(overlap_start, covered_end)] if covered_end > overlap_start + CHAMFER_EPSILON else []
	var covered_start := maxf(overlap_start, crossing)
	return [Vector2(covered_start, overlap_end)] if overlap_end > covered_start + CHAMFER_EPSILON else []


func _edge_record_bottom_crossing(
	start: float,
	end: float,
	bottom_start: float,
	bottom_end: float,
	height: float
) -> float:
	if absf(bottom_end - bottom_start) <= CHAMFER_EPSILON:
		return end
	var t := clampf((height - bottom_start) / (bottom_end - bottom_start), 0.0, 1.0)
	return lerpf(start, end, t)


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


func _chamfered_prism_triangles(primitive: Dictionary, chamfer_context: Dictionary) -> Array[Vector3]:
	var min_x := float(chamfer_context["bounds_min_x"])
	var max_x := float(chamfer_context["bounds_max_x"])
	var min_y := float(chamfer_context["bounds_min_y"])
	var max_y := float(chamfer_context["bounds_max_y"])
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
			match _corner_cut_for_cell(p00, p10, p11, p01, chamfer_context):
				"min_min":
					_add_chamfered_prism_triangle_edges(triangles, boundary_edges, [p10, p11, p01], primitive, chamfer_context, [0, 1])
					_add_corner_cut_cap(triangles, p00, p10, p01, primitive, chamfer_context)
				"max_min":
					_add_chamfered_prism_triangle_edges(triangles, boundary_edges, [p00, p11, p01], primitive, chamfer_context, [1, 2])
					_add_corner_cut_cap(triangles, p10, p00, p11, primitive, chamfer_context)
				"max_max":
					_add_chamfered_prism_triangle_edges(triangles, boundary_edges, [p00, p10, p01], primitive, chamfer_context, [0, 2])
					_add_corner_cut_cap(triangles, p11, p10, p01, primitive, chamfer_context)
				"min_max":
					_add_chamfered_prism_triangle_edges(triangles, boundary_edges, [p00, p10, p11], primitive, chamfer_context, [0, 1])
					_add_corner_cut_cap(triangles, p01, p00, p11, primitive, chamfer_context)
				_:
					_add_chamfered_prism_quad(triangles, boundary_edges, p00, p10, p11, p01, primitive, chamfer_context)
	for edge in boundary_edges.values():
		if int(edge["count"]) == 1:
			_add_chamfered_prism_side(triangles, edge, primitive, chamfer_context)
	return triangles


func _add_chamfered_prism_quad(
	triangles: Array[Vector3],
	boundary_edges: Dictionary,
	p00: Vector2,
	p10: Vector2,
	p11: Vector2,
	p01: Vector2,
	primitive: Dictionary,
	chamfer_context: Dictionary
) -> void:
	if _uses_reverse_corner_diagonal(p00, p10, p01, primitive, chamfer_context):
		_add_chamfered_prism_triangle(triangles, boundary_edges, [p00, p10, p01], primitive, chamfer_context)
		_add_chamfered_prism_triangle(triangles, boundary_edges, [p10, p11, p01], primitive, chamfer_context)
	else:
		_add_chamfered_prism_triangle(triangles, boundary_edges, [p00, p10, p11], primitive, chamfer_context)
		_add_chamfered_prism_triangle(triangles, boundary_edges, [p00, p11, p01], primitive, chamfer_context)


func _uses_reverse_corner_diagonal(
	p00: Vector2,
	p10: Vector2,
	p01: Vector2,
	primitive: Dictionary,
	chamfer_context: Dictionary
) -> bool:
	var min_x := float(chamfer_context["bounds_min_x"])
	var max_x := float(chamfer_context["bounds_max_x"])
	var min_y := float(chamfer_context["bounds_min_y"])
	var max_y := float(chamfer_context["bounds_max_y"])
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
	var shoulder := float(chamfer_context["top"]) - float(chamfer_context["radius"])
	_append_oriented_triangle(
		triangles,
		Vector3(corner.x, corner.y, shoulder),
		_prism_surface_point(edge_a, chamfer_context),
		_prism_surface_point(edge_b, chamfer_context),
		Vector3.UP
	)


func _add_chamfered_prism_triangle(
	triangles: Array[Vector3],
	boundary_edges: Dictionary,
	points: Array,
	primitive: Dictionary,
	chamfer_context: Dictionary
) -> void:
	_add_chamfered_prism_triangle_edges(triangles, boundary_edges, points, primitive, chamfer_context, [0, 1, 2])


func _add_chamfered_prism_triangle_edges(
	triangles: Array[Vector3],
	boundary_edges: Dictionary,
	points: Array,
	primitive: Dictionary,
	chamfer_context: Dictionary,
	edge_indexes: Array
) -> void:
	var a: Vector2 = points[0]
	var b: Vector2 = points[1]
	var c: Vector2 = points[2]
	_append_oriented_triangle(
		triangles,
		_prism_surface_point(a, chamfer_context),
		_prism_surface_point(b, chamfer_context),
		_prism_surface_point(c, chamfer_context),
		Vector3.UP
	)
	_append_oriented_triangle(
		triangles,
		_prism_bottom_point(a, primitive),
		_prism_bottom_point(c, primitive),
		_prism_bottom_point(b, primitive),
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


func _add_chamfered_prism_side(
	triangles: Array[Vector3],
	edge: Dictionary,
	primitive: Dictionary,
	chamfer_context: Dictionary
) -> void:
	var a: Vector2 = edge["a"]
	var b: Vector2 = edge["b"]
	var midpoint := (a + b) / 2.0
	var box_center := Vector2(
		(float(chamfer_context["bounds_min_x"]) + float(chamfer_context["bounds_max_x"])) / 2.0,
		(float(chamfer_context["bounds_min_y"]) + float(chamfer_context["bounds_max_y"])) / 2.0
	)
	var outward := midpoint - box_center
	if outward.length() <= CHAMFER_EPSILON:
		return
	var expected_normal := Vector3(outward.x, 0.0, -outward.y).normalized()
	var top_a := _prism_surface_point(a, chamfer_context)
	var top_b := _prism_surface_point(b, chamfer_context)
	var bottom_a := _prism_bottom_point(a, primitive)
	var bottom_b := _prism_bottom_point(b, primitive)
	_append_oriented_triangle(triangles, top_a, top_b, bottom_b, expected_normal)
	_append_oriented_triangle(triangles, top_a, bottom_b, bottom_a, expected_normal)


func _prism_surface_point(point: Vector2, chamfer_context: Dictionary) -> Vector3:
	return Vector3(point.x, point.y, _prism_surface_height(point, chamfer_context))


func _prism_surface_height(point: Vector2, chamfer_context: Dictionary) -> float:
	var min_x := float(chamfer_context["bounds_min_x"])
	var max_x := float(chamfer_context["bounds_max_x"])
	var min_y := float(chamfer_context["bounds_min_y"])
	var max_y := float(chamfer_context["bounds_max_y"])
	var top := float(chamfer_context["top"])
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


func _prism_bottom_point(point: Vector2, primitive: Dictionary) -> Vector3:
	return Vector3(point.x, point.y, _prism_bottom_height(point, primitive))


func _prism_bottom_height(point: Vector2, primitive: Dictionary) -> float:
	if primitive.get("type", "") != "sloped_segment":
		return float(primitive["bottom"])
	var start := PlanCoordinates.point2(primitive["start"])
	var end := PlanCoordinates.point2(primitive["end"])
	var segment := end - start
	var length_squared := segment.length_squared()
	if length_squared <= CHAMFER_EPSILON:
		return float(primitive["bottom_start"])
	var t := clampf((point - start).dot(segment) / length_squared, 0.0, 1.0)
	return lerpf(float(primitive["bottom_start"]), float(primitive["bottom_end"]), t)


func _corner_cut_for_cell(
	p00: Vector2,
	p10: Vector2,
	p11: Vector2,
	p01: Vector2,
	chamfer_context: Dictionary
) -> String:
	var min_x := float(chamfer_context["bounds_min_x"])
	var max_x := float(chamfer_context["bounds_max_x"])
	var min_y := float(chamfer_context["bounds_min_y"])
	var max_y := float(chamfer_context["bounds_max_y"])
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


func _sloped_segment_node(primitive: Dictionary) -> Node3D:
	var triangles := _sloped_segment_triangles(
		PlanCoordinates.point2(primitive["start"]),
		PlanCoordinates.point2(primitive["end"]),
		float(primitive["width"]),
		float(primitive["bottom_start"]),
		float(primitive["bottom_end"]),
		float(primitive["top"])
	)
	var mesh_instance := MeshInstance3D.new()
	mesh_instance.name = "Stair"
	mesh_instance.mesh = _mesh_from_triangles(triangles)
	mesh_instance.material_override = maze_material
	if not create_collision_shapes:
		return mesh_instance
	var body := StaticBody3D.new()
	body.name = "Stair"
	body.add_child(mesh_instance)
	var collision := CollisionShape3D.new()
	var shape := ConcavePolygonShape3D.new()
	shape.set_faces(PackedVector3Array(triangles))
	collision.shape = shape
	body.add_child(collision)
	return body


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


func _mesh_from_triangles(triangles: Array[Vector3]) -> ArrayMesh:
	var surface := SurfaceTool.new()
	surface.begin(Mesh.PRIMITIVE_TRIANGLES)
	for index in range(0, triangles.size(), 3):
		var a := triangles[index]
		var b := triangles[index + 1]
		var c := triangles[index + 2]
		var normal := (c - a).cross(b - a).normalized()
		for point in [a, b, c]:
			surface.set_normal(normal)
			surface.add_vertex(point)
	return surface.commit()


func _segment_offsets(start: Vector2, end: Vector2, width: float) -> Vector2:
	var direction := (end - start).normalized()
	var normal := Vector2(-direction.y, direction.x)
	return normal * width / 2.0
