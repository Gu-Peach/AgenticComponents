# 四条独立供料线持续供料，取料位被占用时等待。
with process('S12', version='ac-declarative/0.4', devices='./device', task=production(jobs=[
    {'material': 'Spacer01', 'prototype': 'Spacer', 'input': 'F1.out', 'target': 'C5.exit', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer01', 'Disc': 'Disc01', 'Wheel': 'Wheel01', 'Gear': 'Gear01'}},
    {'material': 'Disc01', 'prototype': 'Disc', 'input': 'F2.out', 'target': 'T1.load', 'lane': 'Disc'},
    {'material': 'Wheel01', 'prototype': 'Wheel', 'input': 'F3.out', 'target': 'T1.wheel', 'lane': 'Wheel'},
    {'material': 'Gear01', 'prototype': 'Gear', 'input': 'F4.out', 'target': 'T1.gear', 'lane': 'Gear'},
    {'material': 'Spacer02', 'prototype': 'Spacer', 'input': 'F1.out', 'target': 'C5.exit', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer02', 'Disc': 'Disc02', 'Wheel': 'Wheel02', 'Gear': 'Gear02'}},
    {'material': 'Disc02', 'prototype': 'Disc', 'input': 'F2.out', 'target': 'T1.load', 'lane': 'Disc'},
    {'material': 'Wheel02', 'prototype': 'Wheel', 'input': 'F3.out', 'target': 'T1.wheel', 'lane': 'Wheel'},
    {'material': 'Gear02', 'prototype': 'Gear', 'input': 'F4.out', 'target': 'T1.gear', 'lane': 'Gear'},
    {'material': 'Spacer03', 'prototype': 'Spacer', 'input': 'F1.out', 'target': 'C5.exit', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer03', 'Disc': 'Disc03', 'Wheel': 'Wheel03', 'Gear': 'Gear03'}},
    {'material': 'Disc03', 'prototype': 'Disc', 'input': 'F2.out', 'target': 'T1.load', 'lane': 'Disc'},
    {'material': 'Wheel03', 'prototype': 'Wheel', 'input': 'F3.out', 'target': 'T1.wheel', 'lane': 'Wheel'},
    {'material': 'Gear03', 'prototype': 'Gear', 'input': 'F4.out', 'target': 'T1.gear', 'lane': 'Gear'},
    {'material': 'Spacer04', 'prototype': 'Spacer', 'input': 'F1.out', 'target': 'C5.exit', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer04', 'Disc': 'Disc04', 'Wheel': 'Wheel04', 'Gear': 'Gear04'}},
    {'material': 'Disc04', 'prototype': 'Disc', 'input': 'F2.out', 'target': 'T1.load', 'lane': 'Disc'},
    {'material': 'Wheel04', 'prototype': 'Wheel', 'input': 'F3.out', 'target': 'T1.wheel', 'lane': 'Wheel'},
    {'material': 'Gear04', 'prototype': 'Gear', 'input': 'F4.out', 'target': 'T1.gear', 'lane': 'Gear'},
    {'material': 'Spacer05', 'prototype': 'Spacer', 'input': 'F1.out', 'target': 'C5.exit', 'lane': 'Spacer', 'assembly_members': {'Spacer': 'Spacer05', 'Disc': 'Disc05', 'Wheel': 'Wheel05', 'Gear': 'Gear05'}},
    {'material': 'Disc05', 'prototype': 'Disc', 'input': 'F2.out', 'target': 'T1.load', 'lane': 'Disc'},
    {'material': 'Wheel05', 'prototype': 'Wheel', 'input': 'F3.out', 'target': 'T1.wheel', 'lane': 'Wheel'},
    {'material': 'Gear05', 'prototype': 'Gear', 'input': 'F4.out', 'target': 'T1.gear', 'lane': 'Gear'},
], pallets=[]), goal='./task-spec.json'):
    with seq('five_station_pipeline'):
        with par('initial_four_infeeds', join='all'):
            invoke('initial_feed_spacer', C1, 'transport_to_position', subject_id=subject_id(Spacer01), target=C1.pick)
            invoke('initial_feed_disc', C2, 'transport_to_position', subject_id=subject_id(Disc01), target=C2.pick)
            invoke('initial_feed_wheel', C3, 'transport_to_position', subject_id=subject_id(Wheel01), target=C3.pick)
            invoke('initial_feed_gear', C4, 'transport_to_position', subject_id=subject_id(Gear01), target=C4.pick)
        with seq('b1_station_1'):
            invoke('b1_install_spacer', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer01, source=C1.pick, target=T1.load, grasp='grip'))
            invoke('b1_install_disc', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc01, source=C2.pick, target=T1.load, grasp='grip'))
        with par('b2_index_and_supply', join='all'):
            invoke('b2_index', T1, 'rotate_to_station', angleTag=quantity(72, '°'))
            invoke('b1_feed_spacer', C1, 'transport_to_position', subject_id=subject_id(Spacer02), target=C1.pick)
            invoke('b1_feed_disc', C2, 'transport_to_position', subject_id=subject_id(Disc02), target=C2.pick)
        with par('b2_stations', join='all'):
            with seq('b2_station_1'):
                invoke('b2_install_spacer', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer02, source=C1.pick, target=T1.load, grasp='grip'))
                invoke('b2_install_disc', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc02, source=C2.pick, target=T1.load, grasp='grip'))
            with seq('b2_station_2'):
                invoke('b2_install_wheel', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel01, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('b2_assembly_home', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
        with par('b3_index_and_supply', join='all'):
            invoke('b3_index', T1, 'rotate_to_station', angleTag=quantity(144, '°'))
            invoke('b2_feed_spacer', C1, 'transport_to_position', subject_id=subject_id(Spacer03), target=C1.pick)
            invoke('b2_feed_disc', C2, 'transport_to_position', subject_id=subject_id(Disc03), target=C2.pick)
            invoke('b2_feed_wheel', C3, 'transport_to_position', subject_id=subject_id(Wheel02), target=C3.pick)
        with par('b3_stations', join='all'):
            with seq('b3_station_1'):
                invoke('b3_install_spacer', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer03, source=C1.pick, target=T1.load, grasp='grip'))
                invoke('b3_install_disc', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc03, source=C2.pick, target=T1.load, grasp='grip'))
            with seq('b3_station_2'):
                invoke('b3_install_wheel', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel02, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('b3_assembly_home', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            with seq('b3_station_3'):
                invoke('b3_install_gear', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear01, source=C4.pick, target=T1.gear, grasp='grip'))
        with par('b4_index_and_supply', join='all'):
            invoke('b4_index', T1, 'rotate_to_station', angleTag=quantity(216, '°'))
            invoke('b3_feed_spacer', C1, 'transport_to_position', subject_id=subject_id(Spacer04), target=C1.pick)
            invoke('b3_feed_disc', C2, 'transport_to_position', subject_id=subject_id(Disc04), target=C2.pick)
            invoke('b3_feed_wheel', C3, 'transport_to_position', subject_id=subject_id(Wheel03), target=C3.pick)
            invoke('b3_feed_gear', C4, 'transport_to_position', subject_id=subject_id(Gear02), target=C4.pick)
        with par('b4_stations', join='all'):
            with seq('b4_station_1'):
                invoke('b4_install_spacer', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer04, source=C1.pick, target=T1.load, grasp='grip'))
                invoke('b4_install_disc', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc04, source=C2.pick, target=T1.load, grasp='grip'))
            with seq('b4_station_2'):
                invoke('b4_install_wheel', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel03, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('b4_assembly_home', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            with seq('b4_station_3'):
                invoke('b4_install_gear', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear02, source=C4.pick, target=T1.gear, grasp='grip'))
            invoke('b4_fasten', R2, 'process_material', payload=payload('R2.process_material', material=Gear01, station=T1.fasten, tool='fastener', process='grip'))
        with par('b5_index_and_supply', join='all'):
            invoke('b5_index', T1, 'rotate_to_station', angleTag=quantity(288, '°'))
            invoke('b4_feed_spacer', C1, 'transport_to_position', subject_id=subject_id(Spacer05), target=C1.pick)
            invoke('b4_feed_disc', C2, 'transport_to_position', subject_id=subject_id(Disc05), target=C2.pick)
            invoke('b4_feed_wheel', C3, 'transport_to_position', subject_id=subject_id(Wheel04), target=C3.pick)
            invoke('b4_feed_gear', C4, 'transport_to_position', subject_id=subject_id(Gear03), target=C4.pick)
        with par('b5_stations', join='all'):
            with seq('b5_station_1'):
                invoke('b5_install_spacer', H1, 'carry_material', payload=payload('H1.carry_material', material=Spacer05, source=C1.pick, target=T1.load, grasp='grip'))
                invoke('b5_install_disc', H1, 'carry_material', payload=payload('H1.carry_material', material=Disc05, source=C2.pick, target=T1.load, grasp='grip'))
            with seq('b5_station_2'):
                invoke('b5_install_wheel', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel04, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('b5_assembly_home', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            with seq('b5_station_3'):
                invoke('b5_install_gear', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear03, source=C4.pick, target=T1.gear, grasp='grip'))
            invoke('b5_fasten', R2, 'process_material', payload=payload('R2.process_material', material=Gear02, station=T1.fasten, tool='fastener', process='grip'))
            with seq('b5_station_5'):
                invoke('b5_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear01, source=T1.unload, target=C5.place, grasp='grip'))
                invoke('b5_unload_home', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('b5_outfeed', C5, 'transport_to_position', subject_id=subject_id(Spacer01), target=C5.exit)
                invoke('b5_deliver', C5, 'release_material', subject_id=subject_id(Spacer01))
        with par('b6_index_and_supply', join='all'):
            invoke('b6_index', T1, 'rotate_to_station', angleTag=quantity(0, '°'))
            invoke('b5_feed_wheel', C3, 'transport_to_position', subject_id=subject_id(Wheel05), target=C3.pick)
            invoke('b5_feed_gear', C4, 'transport_to_position', subject_id=subject_id(Gear04), target=C4.pick)
        with par('b6_stations', join='all'):
            with seq('b6_station_2'):
                invoke('b6_install_wheel', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Wheel05, source=C3.pick, target=T1.wheel, grasp='grip'))
                invoke('b6_assembly_home', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            with seq('b6_station_3'):
                invoke('b6_install_gear', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear04, source=C4.pick, target=T1.gear, grasp='grip'))
            invoke('b6_fasten', R2, 'process_material', payload=payload('R2.process_material', material=Gear03, station=T1.fasten, tool='fastener', process='grip'))
            with seq('b6_station_5'):
                invoke('b6_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear02, source=T1.unload, target=C5.place, grasp='grip'))
                invoke('b6_unload_home', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('b6_outfeed', C5, 'transport_to_position', subject_id=subject_id(Spacer02), target=C5.exit)
                invoke('b6_deliver', C5, 'release_material', subject_id=subject_id(Spacer02))
        with par('b7_index_and_supply', join='all'):
            invoke('b7_index', T1, 'rotate_to_station', angleTag=quantity(72, '°'))
            invoke('b6_feed_gear', C4, 'transport_to_position', subject_id=subject_id(Gear05), target=C4.pick)
        with par('b7_stations', join='all'):
            invoke('b7_install_gear', H2, 'carry_material', payload=payload('H2.carry_material', material=Gear05, source=C4.pick, target=T1.gear, grasp='grip'))
            invoke('b7_fasten', R2, 'process_material', payload=payload('R2.process_material', material=Gear04, station=T1.fasten, tool='fastener', process='grip'))
            with seq('b7_station_5'):
                invoke('b7_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear03, source=T1.unload, target=C5.place, grasp='grip'))
                invoke('b7_unload_home', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('b7_outfeed', C5, 'transport_to_position', subject_id=subject_id(Spacer03), target=C5.exit)
                invoke('b7_deliver', C5, 'release_material', subject_id=subject_id(Spacer03))
        invoke('b8_index', T1, 'rotate_to_station', angleTag=quantity(144, '°'))
        with par('b8_stations', join='all'):
            invoke('b8_fasten', R2, 'process_material', payload=payload('R2.process_material', material=Gear05, station=T1.fasten, tool='fastener', process='grip'))
            with seq('b8_station_5'):
                invoke('b8_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear04, source=T1.unload, target=C5.place, grasp='grip'))
                invoke('b8_unload_home', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                invoke('b8_outfeed', C5, 'transport_to_position', subject_id=subject_id(Spacer04), target=C5.exit)
                invoke('b8_deliver', C5, 'release_material', subject_id=subject_id(Spacer04))
        invoke('b9_index', T1, 'rotate_to_station', angleTag=quantity(216, '°'))
        with seq('b9_station_5'):
            invoke('b9_unload', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=Gear05, source=T1.unload, target=C5.place, grasp='grip'))
            invoke('b9_unload_home', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
            invoke('b9_outfeed', C5, 'transport_to_position', subject_id=subject_id(Spacer05), target=C5.exit)
            invoke('b9_deliver', C5, 'release_material', subject_id=subject_id(Spacer05))
