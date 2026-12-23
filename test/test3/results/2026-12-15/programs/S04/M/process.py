with process('S04', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1), goal='./task-spec.json'):
    with seq('seq_1'):
        with repeat('repeat_1', over=task.pallets, bind='pallet', limit=task.pallet_count):
            with seq('seq_2'):
                invoke('C5_transport_to_position_1', C5, 'transport_to_position', subject_id=subject_id(pallet.id), target=C5.station1)
                with repeat('repeat_2', over=select(pallet.items, category='A'), bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_3'):
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=item.source, target=S1A.place))
                        invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                        invoke('S1B_transport_to_exit_1', S1B, 'transport_to_exit', subject_id=subject_id(item.material))
                        invoke('S1B_release_material_1', S1B, 'release_material', subject_id=subject_id(item.material))
                invoke('C5_transport_to_position_2', C5, 'transport_to_position', subject_id=subject_id(pallet.id), target=C5.station2)
                with repeat('repeat_3', over=select(pallet.items, category='cover'), bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_4'):
                        invoke('R2_pick_and_place_1', R2, 'pick_and_place', payload=payload('R2.pick_and_place', material=item.material, source=item.source, target=S2A.place))
                        invoke('R2_move_to_pose_1', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target=R2.home))
                        invoke('S2B_transport_to_exit_1', S2B, 'transport_to_exit', subject_id=subject_id(item.material))
                        invoke('S2B_release_material_1', S2B, 'release_material', subject_id=subject_id(item.material))
                invoke('C5_transport_to_position_3', C5, 'transport_to_position', subject_id=subject_id(pallet.id), target=C5.station3)
                with repeat('repeat_4', over=select(pallet.items, category='B'), bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_5'):
                        invoke('R3_pick_and_place_1', R3, 'pick_and_place', payload=payload('R3.pick_and_place', material=item.material, source=item.source, target=S3A.place))
                        invoke('R3_move_to_pose_1', R3, 'move_to_pose', payload=payload('R3.move_to_pose', target=R3.home))
                        invoke('S3B_transport_to_exit_1', S3B, 'transport_to_exit', subject_id=subject_id(item.material))
                        invoke('S3B_release_material_1', S3B, 'release_material', subject_id=subject_id(item.material))
                invoke('C5_transport_to_position_4', C5, 'transport_to_position', subject_id=subject_id(pallet.id), target=C5.exit)
