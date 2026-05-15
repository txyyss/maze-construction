class_name MazeBuilder
extends Node3D

const PlanCoordinates = preload("res://scripts/plan_coordinates.gd")

var maze_material := StandardMaterial3D.new()
var base_material := StandardMaterial3D.new()
var solution_material := StandardMaterial3D.new()
var show_solution := false
@export var create_collision_shapes := false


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
	for primitive in plan.get("maze_primitives", []):
		match primitive["type"]:
			"box":
				maze_root.add_child(_box_node(primitive))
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


func _box_node(primitive: Dictionary) -> Node3D:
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
