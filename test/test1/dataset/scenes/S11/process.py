# 一周期内各工区并行，所有参与者退回后才分度。R3 从第四工区抓取总成，卸料后回到原位。
with process('S11', version='ac-declarative/0.4', devices='./device', task=production(jobs=[
    {'id': 'JDoor01', 'material': 'Door01', 'input': 'DoorRack.Door01', 'target': 'C2.exit', 'phase': 'stock'},
    {'id': 'JLeft01', 'material': 'Left01', 'input': 'BraceRack.Left01', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight01', 'material': 'Right01', 'input': 'BraceRack.Right01', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JDoor02', 'material': 'Door02', 'input': 'DoorRack.Door02', 'target': 'C2.exit', 'phase': 'stock'},
    {'id': 'JLeft02', 'material': 'Left02', 'input': 'BraceRack.Left02', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight02', 'material': 'Right02', 'input': 'BraceRack.Right02', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JDoor03', 'material': 'Door03', 'input': 'DoorRack.Door03', 'target': 'C2.exit', 'phase': 'stock'},
    {'id': 'JLeft03', 'material': 'Left03', 'input': 'BraceRack.Left03', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight03', 'material': 'Right03', 'input': 'BraceRack.Right03', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JDoor04', 'material': 'Door04', 'input': 'DoorRack.Door04', 'target': 'C2.exit', 'phase': 'steady', 'left': 'Left04', 'right': 'Right04', 'left_input': 'BraceRack.Left04', 'right_input': 'BraceRack.Right04', 'first': 'Door03', 'second': 'Left02', 'finished': 'Door01', 'finished_grip': 'Right01', 'angle': 270},
    {'id': 'JLeft04', 'material': 'Left04', 'input': 'BraceRack.Left04', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight04', 'material': 'Right04', 'input': 'BraceRack.Right04', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JDoor05', 'material': 'Door05', 'input': 'DoorRack.Door05', 'target': 'C2.exit', 'phase': 'steady', 'left': 'Left05', 'right': 'Right05', 'left_input': 'BraceRack.Left05', 'right_input': 'BraceRack.Right05', 'first': 'Door04', 'second': 'Left03', 'finished': 'Door02', 'finished_grip': 'Right02', 'angle': 0},
    {'id': 'JLeft05', 'material': 'Left05', 'input': 'BraceRack.Left05', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight05', 'material': 'Right05', 'input': 'BraceRack.Right05', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JDoor06', 'material': 'Door06', 'input': 'DoorRack.Door06', 'target': 'C2.exit', 'phase': 'steady', 'left': 'Left06', 'right': 'Right06', 'left_input': 'BraceRack.Left06', 'right_input': 'BraceRack.Right06', 'first': 'Door05', 'second': 'Left04', 'finished': 'Door03', 'finished_grip': 'Right03', 'angle': 90},
    {'id': 'JLeft06', 'material': 'Left06', 'input': 'BraceRack.Left06', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight06', 'material': 'Right06', 'input': 'BraceRack.Right06', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JDoor07', 'material': 'Door07', 'input': 'DoorRack.Door07', 'target': 'C2.exit', 'phase': 'steady', 'left': 'Left07', 'right': 'Right07', 'left_input': 'BraceRack.Left07', 'right_input': 'BraceRack.Right07', 'first': 'Door06', 'second': 'Left05', 'finished': 'Door04', 'finished_grip': 'Right04', 'angle': 180},
    {'id': 'JLeft07', 'material': 'Left07', 'input': 'BraceRack.Left07', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight07', 'material': 'Right07', 'input': 'BraceRack.Right07', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JDoor08', 'material': 'Door08', 'input': 'DoorRack.Door08', 'target': 'C2.exit', 'phase': 'steady', 'left': 'Left08', 'right': 'Right08', 'left_input': 'BraceRack.Left08', 'right_input': 'BraceRack.Right08', 'first': 'Door07', 'second': 'Left06', 'finished': 'Door05', 'finished_grip': 'Right05', 'angle': 270},
    {'id': 'JLeft08', 'material': 'Left08', 'input': 'BraceRack.Left08', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight08', 'material': 'Right08', 'input': 'BraceRack.Right08', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JDoor09', 'material': 'Door09', 'input': 'DoorRack.Door09', 'target': 'C2.exit', 'phase': 'steady', 'left': 'Left09', 'right': 'Right09', 'left_input': 'BraceRack.Left09', 'right_input': 'BraceRack.Right09', 'first': 'Door08', 'second': 'Left07', 'finished': 'Door06', 'finished_grip': 'Right06', 'angle': 0},
    {'id': 'JLeft09', 'material': 'Left09', 'input': 'BraceRack.Left09', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight09', 'material': 'Right09', 'input': 'BraceRack.Right09', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JDoor10', 'material': 'Door10', 'input': 'DoorRack.Door10', 'target': 'C2.exit', 'phase': 'steady', 'left': 'Left10', 'right': 'Right10', 'left_input': 'BraceRack.Left10', 'right_input': 'BraceRack.Right10', 'first': 'Door09', 'second': 'Left08', 'finished': 'Door07', 'finished_grip': 'Right07', 'angle': 90},
    {'id': 'JLeft10', 'material': 'Left10', 'input': 'BraceRack.Left10', 'target': 'T1.load', 'phase': 'stock'},
    {'id': 'JRight10', 'material': 'Right10', 'input': 'BraceRack.Right10', 'target': 'T1.load', 'phase': 'stock'},
], pallets=[]), goal='./task-spec.json'):
    with seq('door_pipeline'):
        with seq('b01_lane1'):
            invoke('b01_load_Door', H1, 'carry_material', payload=payload('H1.carry_material', material=Door01, source=DoorRack.Door01, target=T1.load, grasp='grip'))
            invoke('b01_load_Left', H1, 'carry_material', payload=payload('H1.carry_material', material=Left01, source=BraceRack.Left01, target=T1.load, grasp='grip'))
            invoke('b01_load_Right', H1, 'carry_material', payload=payload('H1.carry_material', material=Right01, source=BraceRack.Right01, target=T1.load, grasp='grip'))
        invoke('b02_index', T1, 'rotate_to_station', angleTag=quantity(90, '°'))
        with par('b02_stations', join='all'):
            with seq('b02_lane1'):
                invoke('b02_load_Door', H1, 'carry_material', payload=payload('H1.carry_material', material=Door02, source=DoorRack.Door02, target=T1.load, grasp='grip'))
                invoke('b02_load_Left', H1, 'carry_material', payload=payload('H1.carry_material', material=Left02, source=BraceRack.Left02, target=T1.load, grasp='grip'))
                invoke('b02_load_Right', H1, 'carry_material', payload=payload('H1.carry_material', material=Right02, source=BraceRack.Right02, target=T1.load, grasp='grip'))
            invoke('b02_process_R1', R1, 'process_material', payload=payload('R1.process_material', material=Door01, station=T1.first, tool='torch', process='work'))
        invoke('b03_index', T1, 'rotate_to_station', angleTag=quantity(180, '°'))
        with par('b03_stations', join='all'):
            with seq('b03_lane1'):
                invoke('b03_load_Door', H1, 'carry_material', payload=payload('H1.carry_material', material=Door03, source=DoorRack.Door03, target=T1.load, grasp='grip'))
                invoke('b03_load_Left', H1, 'carry_material', payload=payload('H1.carry_material', material=Left03, source=BraceRack.Left03, target=T1.load, grasp='grip'))
                invoke('b03_load_Right', H1, 'carry_material', payload=payload('H1.carry_material', material=Right03, source=BraceRack.Right03, target=T1.load, grasp='grip'))
            invoke('b03_process_R1', R1, 'process_material', payload=payload('R1.process_material', material=Door02, station=T1.first, tool='torch', process='work'))
            invoke('b03_process_R2', R2, 'process_material', payload=payload('R2.process_material', material=Left01, station=T1.second, tool='torch', process='work'))
        with repeat('steady_cycles', over=select(task.jobs, phase='steady'), bind='beat', limit=task.job_count):
            with seq('steady_cycle'):
                invoke('steady_index', T1, 'rotate_to_station', angleTag=quantity(beat.angle, '°'))
                with par('steady_stations', join='all'):
                    with seq('steady_lane1'):
                        invoke('steady_load_Door', H1, 'carry_material', payload=payload('H1.carry_material', material=beat.material, source=beat.input, target=T1.load, grasp='grip'))
                        invoke('steady_load_Left', H1, 'carry_material', payload=payload('H1.carry_material', material=beat.left, source=beat.left_input, target=T1.load, grasp='grip'))
                        invoke('steady_load_Right', H1, 'carry_material', payload=payload('H1.carry_material', material=beat.right, source=beat.right_input, target=T1.load, grasp='grip'))
                    invoke('steady_process_R1', R1, 'process_material', payload=payload('R1.process_material', material=beat.first, station=T1.first, tool='torch', process='work'))
                    invoke('steady_process_R2', R2, 'process_material', payload=payload('R2.process_material', material=beat.second, station=T1.second, tool='torch', process='work'))
                    with seq('steady_lane4'):
                        invoke('steady_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=beat.finished_grip, source=T1.unload, target=C1.place, grasp='grip'))
                        invoke('steady_home', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                        invoke('steady_convey', C2, 'transport_to_position', subject_id=subject_id(beat.finished), target=C2.exit)
                        invoke('steady_deliver', C2, 'release_material', subject_id=subject_id(beat.finished))
        invoke('b11_index', T1, 'rotate_to_station', angleTag=quantity(180, '°'))
        with par('b11_stations', join='all'):
            invoke('b11_process_R1', R1, 'process_material', payload=payload('R1.process_material', material=Door10, station=T1.first, tool='torch', process='work'))
            invoke('b11_process_R2', R2, 'process_material', payload=payload('R2.process_material', material=Left09, station=T1.second, tool='torch', process='work'))
            with seq('b11_lane3'):
                invoke('b11_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right08, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('b11_home', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('b11_convey', C2, 'transport_to_position', subject_id=subject_id(Door08), target=C2.exit)
                invoke('b11_deliver', C2, 'release_material', subject_id=subject_id(Door08))
        invoke('b12_index', T1, 'rotate_to_station', angleTag=quantity(270, '°'))
        with par('b12_stations', join='all'):
            invoke('b12_process_R2', R2, 'process_material', payload=payload('R2.process_material', material=Left10, station=T1.second, tool='torch', process='work'))
            with seq('b12_lane2'):
                invoke('b12_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right09, source=T1.unload, target=C1.place, grasp='grip'))
                invoke('b12_home', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('b12_convey', C2, 'transport_to_position', subject_id=subject_id(Door09), target=C2.exit)
                invoke('b12_deliver', C2, 'release_material', subject_id=subject_id(Door09))
        invoke('b13_index', T1, 'rotate_to_station', angleTag=quantity(0, '°'))
        with seq('b13_lane1'):
            invoke('b13_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Right10, source=T1.unload, target=C1.place, grasp='grip'))
            invoke('b13_home', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
            invoke('b13_convey', C2, 'transport_to_position', subject_id=subject_id(Door10), target=C2.exit)
            invoke('b13_deliver', C2, 'release_material', subject_id=subject_id(Door10))
