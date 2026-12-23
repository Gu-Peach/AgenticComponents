with process('S02', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=6, per_carrier={'lower': 12, 'cover': 1, 'upper': 12}), goal='./task-spec.json'):
    with repeat('repeat_1', over=task.pallets, bind='pallet', limit=task.pallet_count):
        with seq('seq_1'):
            with seq('seq_2'):
                invoke('C5_transport_to_position_1', C5, 'transport_to_position', subject_id=subject_id(pallet.id), target=C5.station1)
                with repeat('repeat_2', over=select(pallet.items, category='lower'), bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_3'):
                        invoke('S1B_transport_to_position_1', S1B, 'transport_to_position', subject_id=subject_id(item.material), target=S1B.pick)
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=S1B.pick, target=item.target))
                        invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
            with seq('seq_4'):
                invoke('C5_transport_to_position_2', C5, 'transport_to_position', subject_id=subject_id(pallet.id), target=C5.station2)
                with repeat('repeat_3', over=select(pallet.items, category='cover'), bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_5'):
                        invoke('S2B_transport_to_position_1', S2B, 'transport_to_position', subject_id=subject_id(item.material), target=S2B.pick)
                        invoke('R2_pick_and_place_1', R2, 'pick_and_place', payload=payload('R2.pick_and_place', material=item.material, source=S2B.pick, target=item.target))
                        invoke('R2_move_to_pose_1', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target=R2.home))
            with seq('seq_6'):
                invoke('C5_transport_to_position_3', C5, 'transport_to_position', subject_id=subject_id(pallet.id), target=C5.station3)
                with repeat('repeat_4', over=select(pallet.items, category='upper'), bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_7'):
                        invoke('S3B_transport_to_position_1', S3B, 'transport_to_position', subject_id=subject_id(item.material), target=S3B.pick)
                        invoke('R3_pick_and_place_1', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=item.material, source=S3B.pick, target=item.target))
                        invoke('R3_move_to_pose_1', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
            with seq('seq_8'):
                invoke('C5_transport_to_position_4', C5, 'transport_to_position', subject_id=subject_id(pallet.id), target=C5.exit)
                invoke('C5_release_material_1', C5, 'release_material', subject_id=subject_id(pallet.id))
                invoke('C5_stop_conveying_1', C5, 'stop_conveying')
