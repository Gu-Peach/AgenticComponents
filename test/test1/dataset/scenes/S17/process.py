# 五张板各切出三类零件。箱满五件才允许取得该组。
with process('S17', version='ac-declarative/0.4', devices='./device', task=production(jobs=[
    {'material': 'S01', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A01', 'b': 'B01', 'c': 'C01', 'input': 'Feed.entry', 'target': 'C2.exit'},
    {'material': 'A01', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'B01', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'C01', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'S02', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A02', 'b': 'B02', 'c': 'C02', 'input': 'Feed.entry', 'target': 'C2.exit'},
    {'material': 'A02', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'B02', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'C02', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'S03', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A03', 'b': 'B03', 'c': 'C03', 'input': 'Feed.entry', 'target': 'C2.exit'},
    {'material': 'A03', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'B03', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'C03', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'S04', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A04', 'b': 'B04', 'c': 'C04', 'input': 'Feed.entry', 'target': 'C2.exit'},
    {'material': 'A04', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'B04', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'C04', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'S05', 'prototype': 'Sheet', 'kind': 'sheet', 'a': 'A05', 'b': 'B05', 'c': 'C05', 'input': 'Feed.entry', 'target': 'C2.exit'},
    {'material': 'A05', 'prototype': 'A', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'B05', 'prototype': 'B', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
    {'material': 'C05', 'prototype': 'C', 'kind': 'part', 'input': 'C3.sort', 'target': 'C4.exit'},
], pallets=[]), goal='./task-spec.json'):
    with par('line_and_logistics', join='all'):
        with repeat('sheets', over=select(task.jobs, kind='sheet'), bind='s', limit=task.job_count):
            with seq('cut_and_sort'):
                invoke('feed_sheet', C1, 'transport_to_position', subject_id=subject_id(s.material), target=C1.pick)
                invoke('gantry_to_feed', Rail, 'move_to_location', target=Rail.feed)
                invoke('lift_blank', Lift, 'accept_material', payload=payload('Lift.accept_material', material=s.material, source=C1.pick))
                invoke('carry_blank', Rail, 'move_to_location', target=Rail.table)
                invoke('seat_blank', Lift, 'release_material', payload=payload('Lift.release_material', material=s.material, target=C3.sort))
                invoke('enter_laser', C3, 'transport_to_position', subject_id=subject_id(s.material), target=C3.cut)
                invoke('cut_contours', Laser, 'machine_material', subject_id=subject_id(s.material))
                invoke('return_for_sorting', C3, 'transport_to_position', subject_id=subject_id(s.material), target=C3.sort)
                invoke('sort_A', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=s.a, source=C3.sort, target=BinA.load, grasp='grip'))
                invoke('sort_B', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=s.b, source=C3.sort, target=BinB.load, grasp='grip'))
                invoke('sort_C', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=s.c, source=C3.sort, target=BinC.load, grasp='grip'))
                invoke('clear_sorting', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                invoke('lift_skeleton', Lift, 'accept_material', payload=payload('Lift.accept_material', material=s.material, source=C3.sort))
                invoke('carry_skeleton', Rail, 'move_to_location', target=Rail.waste)
                invoke('place_skeleton', Lift, 'release_material', payload=payload('Lift.release_material', material=s.material, target=C2.drop))
                invoke('take_scrap', C2, 'transport_to_position', subject_id=subject_id(s.material), target=C2.exit)
                invoke('remove_scrap', C2, 'release_material', subject_id=subject_id(s.material))
        with par('full_bin_deliveries', join='all'):
            with seq('deliver_group_A'):
                invoke('collect_A', AGV, 'transport_group', group='GA', source=BinA.pickup, target=AGV.unload)
                invoke('ship_A', C4, 'transport_to_position', subject_id=subject_id(A01), target=C4.exit)
                invoke('deliver_A', C4, 'release_material', subject_id=subject_id(A01))
            with seq('deliver_group_B'):
                invoke('collect_B', AGV, 'transport_group', group='GB', source=BinB.pickup, target=AGV.unload)
                invoke('ship_B', C4, 'transport_to_position', subject_id=subject_id(B01), target=C4.exit)
                invoke('deliver_B', C4, 'release_material', subject_id=subject_id(B01))
            with seq('deliver_group_C'):
                invoke('collect_C', AGV, 'transport_group', group='GC', source=BinC.pickup, target=AGV.unload)
                invoke('ship_C', C4, 'transport_to_position', subject_id=subject_id(C01), target=C4.exit)
                invoke('deliver_C', C4, 'release_material', subject_id=subject_id(C01))
