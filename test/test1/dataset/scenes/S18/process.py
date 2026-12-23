# 进料横移台把成对空盘分配给两条线。来料按奇偶分配，出料横移台将满盘送往同一末端。
with process('S18', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=4, per_carrier={'box':6}), goal='./task-spec.json'):
    with seq('load_and_park'):
        invoke('g1_take_P01', Infeed, 'transport_to_position', subject_id=subject_id(P01), target=Infeed.receive)
        invoke('g1_dock_P01', Lane1, 'transport_to_position', subject_id=subject_id(P01), target=Lane1.load)
        invoke('g1_take_P02', Infeed, 'transport_to_position', subject_id=subject_id(P02), target=Infeed.receive)
        invoke('g1_divert', Transfer, 'move_to_location', target=Transfer.far)
        invoke('g1_dock_P02', Lane2, 'transport_to_position', subject_id=subject_id(P02), target=Lane2.load)
        invoke('g1_reset_infeed', Transfer, 'move_to_location', target=Transfer.near)
        with par('g1_load_both', join='all'):
            with repeat('g1_R1_pallet', over=select(task.pallets, id='P01'), bind='p', limit=task.pallet_count):
                with repeat('g1_R1_boxes', over=p.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('g1_load_R1'):
                        invoke('g1_present_R1', Belt, 'transport_to_position', subject_id=subject_id(item.material), target=Belt.near)
                        invoke('g1_place_R1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=Belt.near, target=item.target, grasp='grip'))
            with repeat('g1_R2_pallet', over=select(task.pallets, id='P02'), bind='p', limit=task.pallet_count):
                with repeat('g1_R2_boxes', over=p.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('g1_load_R2'):
                        invoke('g1_present_R2', Belt, 'transport_to_position', subject_id=subject_id(item.material), target=Belt.far)
                        invoke('g1_place_R2', R2, 'pick_and_place', payload=payload('R2.pick_and_place', material=item.material, source=Belt.far, target=item.target, grasp='grip'))
        with par('g1_retreat', join='all'):
            invoke('g1_home_R1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('g1_home_R2', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target=R2.home))
        invoke('g1_receive_P01', Return, 'move_to_location', target=Return.near)
        invoke('g1_merge_P01', Lane1, 'transport_to_position', subject_id=subject_id(P01), target=Lane1.merge)
        invoke('g1_align_P01', Return, 'move_to_location', target=Return.out)
        invoke('g1_park_P01', End, 'transport_to_position', subject_id=subject_id(P01), target=End.park01)
        invoke('g1_receive_P02', Return, 'move_to_location', target=Return.far)
        invoke('g1_merge_P02', Lane2, 'transport_to_position', subject_id=subject_id(P02), target=Lane2.merge)
        invoke('g1_align_P02', Return, 'move_to_location', target=Return.out)
        invoke('g1_park_P02', End, 'transport_to_position', subject_id=subject_id(P02), target=End.park02)
        invoke('g2_take_P03', Infeed, 'transport_to_position', subject_id=subject_id(P03), target=Infeed.receive)
        invoke('g2_dock_P03', Lane1, 'transport_to_position', subject_id=subject_id(P03), target=Lane1.load)
        invoke('g2_take_P04', Infeed, 'transport_to_position', subject_id=subject_id(P04), target=Infeed.receive)
        invoke('g2_divert', Transfer, 'move_to_location', target=Transfer.far)
        invoke('g2_dock_P04', Lane2, 'transport_to_position', subject_id=subject_id(P04), target=Lane2.load)
        invoke('g2_reset_infeed', Transfer, 'move_to_location', target=Transfer.near)
        with par('g2_load_both', join='all'):
            with repeat('g2_R1_pallet', over=select(task.pallets, id='P03'), bind='p', limit=task.pallet_count):
                with repeat('g2_R1_boxes', over=p.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('g2_load_R1'):
                        invoke('g2_present_R1', Belt, 'transport_to_position', subject_id=subject_id(item.material), target=Belt.near)
                        invoke('g2_place_R1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=Belt.near, target=item.target, grasp='grip'))
            with repeat('g2_R2_pallet', over=select(task.pallets, id='P04'), bind='p', limit=task.pallet_count):
                with repeat('g2_R2_boxes', over=p.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('g2_load_R2'):
                        invoke('g2_present_R2', Belt, 'transport_to_position', subject_id=subject_id(item.material), target=Belt.far)
                        invoke('g2_place_R2', R2, 'pick_and_place', payload=payload('R2.pick_and_place', material=item.material, source=Belt.far, target=item.target, grasp='grip'))
        with par('g2_retreat', join='all'):
            invoke('g2_home_R1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('g2_home_R2', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target=R2.home))
        invoke('g2_receive_P03', Return, 'move_to_location', target=Return.near)
        invoke('g2_merge_P03', Lane1, 'transport_to_position', subject_id=subject_id(P03), target=Lane1.merge)
        invoke('g2_align_P03', Return, 'move_to_location', target=Return.out)
        invoke('g2_park_P03', End, 'transport_to_position', subject_id=subject_id(P03), target=End.park03)
        invoke('g2_receive_P04', Return, 'move_to_location', target=Return.far)
        invoke('g2_merge_P04', Lane2, 'transport_to_position', subject_id=subject_id(P04), target=Lane2.merge)
        invoke('g2_align_P04', Return, 'move_to_location', target=Return.out)
        invoke('g2_park_P04', End, 'transport_to_position', subject_id=subject_id(P04), target=End.park04)
