# 一套轮毂总成，共用工作台上的装配轴心。
with process('S09', version='ac-declarative/0.4', devices='./device', task=production(jobs=[
    {'id': 'J1', 'material': 'Spacer', 'input': 'Bin1.stock', 'target': 'Bench.spacer'},
    {'id': 'J2', 'material': 'Disc', 'input': 'Bin2.stock', 'target': 'Bench.disc'},
    {'id': 'J3', 'material': 'Wheel', 'input': 'Feed.stock', 'target': 'C2.exit'},
    {'id': 'J4', 'material': 'Gear', 'input': 'Bin3.stock', 'target': 'Bench.gear'},
], pallets=[]), goal='./task-spec.json'):
    with seq('assemble_one_wheel'):
        with par('infeed_and_manual_loading', join='all'):
            invoke('feed_wheel', C1, 'transport_to_position', subject_id=subject_id(Wheel), target=C1.pick)
            with seq('build_base'):
                invoke('place_spacer', H1, 'carry_material', payload=payload('H1.carry_material',
                       material=Spacer, source=Bin1.stock, target=Bench.spacer, grasp='grip'))
                invoke('place_disc', H1, 'carry_material', payload=payload('H1.carry_material',
                       material=Disc, source=Bin2.stock, target=Bench.disc, grasp='grip'))
        invoke('place_wheel', R1, 'pick_and_place', payload=payload('R1.pick_and_place',
               material=Wheel, source=C1.pick, target=Bench.wheel, grasp='grip'))
        invoke('clear_bench', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
        invoke('place_gear', H1, 'carry_material', payload=payload('H1.carry_material',
               material=Gear, source=Bin3.stock, target=Bench.gear, grasp='grip'))
        invoke('approach_fastener', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=Stand.coupling))
        invoke('take_fastener', R1, 'grip')
        invoke('secure_assembly', R1, 'process_material', payload=payload('R1.process_material',
               material=Gear, station=Bench.gear, tool='fastener', process='grip'))
        invoke('return_fastener', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=Stand.coupling))
        invoke('park_fastener', R1, 'release')
        invoke('unload_assembly', R1, 'pick_and_place', payload=payload('R1.pick_and_place',
               material=Gear, source=Bench.gear, target=C2.entry, grasp='grip'))
        invoke('retreat', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
        invoke('deliver_assembly', C2, 'transport_to_position', subject_id=subject_id(Wheel), target=C2.exit)
