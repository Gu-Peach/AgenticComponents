with process('S18', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=4, per_carrier={'box': 6}), goal='./task-spec.json'):
    with seq('edit_seq_1'):
        invoke('Infeed_transport_to_position_1', Infeed, 'transport_to_position', subject_id=subject_id(P01), target=Infeed.receive)
        invoke('Lane1_transport_to_position_1', Lane1, 'transport_to_position', subject_id=subject_id(P01), target=Lane1.load)
        invoke('Infeed_transport_to_position_2', Infeed, 'transport_to_position', subject_id=subject_id(P02), target=Infeed.receive)
        invoke('Transfer_move_to_location_2', Transfer, 'move_to_location', target=Transfer.far)
        invoke('Lane2_transport_to_position_1', Lane2, 'transport_to_position', subject_id=subject_id(P02), target=Lane2.load)
        invoke('Transfer_move_to_location_1', Transfer, 'move_to_location', target=Transfer.near)
        with par('edit_par_1', join='all'):
            with repeat('edit_repeat_1', over=select(task.pallets, id='P01'), bind='pallet', limit=task.pallet_count):
                with repeat('edit_repeat_5', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('edit_seq_2'):
                        invoke('Belt_transport_to_position_1', Belt, 'transport_to_position', subject_id=subject_id(item.material), target=Belt.near)
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=Belt.near, target=item.target, grasp='grip'))
            with repeat('edit_repeat_2', over=select(task.pallets, id='P02'), bind='pallet', limit=task.pallet_count):
                with repeat('edit_repeat_6', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('edit_seq_3'):
                        invoke('Belt_transport_to_position_2', Belt, 'transport_to_position', subject_id=subject_id(item.material), target=Belt.far)
                        invoke('R2_pick_and_place_1', R2, 'pick_and_place', payload=payload('R2.pick_and_place', material=item.material, source=Belt.far, target=item.target, grasp='grip'))
        with par('edit_par_2', join='all'):
            invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('R2_move_to_pose_1', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target=R2.home))
        invoke('Return_move_to_location_1', Return, 'move_to_location', target=Return.near)
        invoke('Lane1_transport_to_position_2', Lane1, 'transport_to_position', subject_id=subject_id(P01), target=Lane1.merge)
        invoke('Return_move_to_location_2', Return, 'move_to_location', target=Return.out)
        invoke('End_transport_to_position_1', End, 'transport_to_position', subject_id=subject_id(P01), target=End.park01)
        invoke('Return_move_to_location_3', Return, 'move_to_location', target=Return.far)
        invoke('Lane2_transport_to_position_2', Lane2, 'transport_to_position', subject_id=subject_id(P02), target=Lane2.merge)
        invoke('Return_move_to_location_4', Return, 'move_to_location', target=Return.out)
        invoke('End_transport_to_position_2', End, 'transport_to_position', subject_id=subject_id(P02), target=End.park02)
        invoke('Infeed_transport_to_position_3', Infeed, 'transport_to_position', subject_id=subject_id(P03), target=Infeed.receive)
        invoke('Lane1_transport_to_position_3', Lane1, 'transport_to_position', subject_id=subject_id(P03), target=Lane1.load)
        invoke('Infeed_transport_to_position_4', Infeed, 'transport_to_position', subject_id=subject_id(P04), target=Infeed.receive)
        invoke('edit_required_1', Transfer, 'move_to_location', target=Transfer.far)
        invoke('Lane2_transport_to_position_3', Lane2, 'transport_to_position', subject_id=subject_id(P04), target=Lane2.load)
        invoke('edit_required_2', Transfer, 'move_to_location', target=Transfer.near)
        with par('edit_par_3', join='all'):
            with repeat('edit_repeat_3', over=select(task.pallets, id='P03'), bind='pallet', limit=task.pallet_count):
                with repeat('edit_repeat_7', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('edit_seq_4'):
                        invoke('Belt_transport_to_position_3', Belt, 'transport_to_position', subject_id=subject_id(item.material), target=Belt.near)
                        invoke('R1_pick_and_place_2', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=Belt.near, target=item.target, grasp='grip'))
            with repeat('edit_repeat_4', over=select(task.pallets, id='P04'), bind='pallet', limit=task.pallet_count):
                with repeat('edit_repeat_8', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('edit_seq_5'):
                        invoke('Belt_transport_to_position_4', Belt, 'transport_to_position', subject_id=subject_id(item.material), target=Belt.far)
                        invoke('R2_pick_and_place_2', R2, 'pick_and_place', payload=payload('R2.pick_and_place', material=item.material, source=Belt.far, target=item.target, grasp='grip'))
        with par('edit_par_4', join='all'):
            invoke('R1_move_to_pose_2', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            invoke('R2_move_to_pose_2', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target=R2.home))
        invoke('Return_move_to_location_5', Return, 'move_to_location', target=Return.near)
        invoke('Lane1_transport_to_position_4', Lane1, 'transport_to_position', subject_id=subject_id(P03), target=Lane1.merge)
        invoke('Return_move_to_location_6', Return, 'move_to_location', target=Return.out)
        invoke('End_transport_to_position_3', End, 'transport_to_position', subject_id=subject_id(P03), target=End.park03)
        invoke('Return_move_to_location_7', Return, 'move_to_location', target=Return.far)
        invoke('Lane2_transport_to_position_4', Lane2, 'transport_to_position', subject_id=subject_id(P04), target=Lane2.merge)
        invoke('Return_move_to_location_8', Return, 'move_to_location', target=Return.out)
        invoke('End_transport_to_position_4', End, 'transport_to_position', subject_id=subject_id(P04), target=End.park04)
