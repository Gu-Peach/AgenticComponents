with process('S01', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=3), goal='./task-spec.json'):
    with repeat('repeat_1', over=task.pallets, bind='pallet', limit=task.pallet_count):
        with seq('seq_1'):
            with seq('seq_2'):
                invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(pallet.id), target='scene.sorting')
            with par('par_1', join='all'):
                with repeat('repeat_2', over=select(pallet.items, category='A'), bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_3'):
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=item.source, target=C4.entry))
                        invoke('C4_transport_to_exit_1', C4, 'transport_to_exit', subject_id=subject_id(item.material))
                        invoke('C4_release_material_1', C4, 'release_material', subject_id=subject_id(item.material))
                        invoke('C4_stop_conveying_1', C4, 'stop_conveying')
                with repeat('repeat_3', over=select(pallet.items, category='B'), bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_4'):
                        invoke('R2_pick_and_place_1', R2, 'pick_and_place', payload=payload('R2.pick_and_place', material=item.material, source=item.source, target=C3.entry))
                        invoke('C3_transport_to_exit_1', C3, 'transport_to_exit', subject_id=subject_id(item.material))
                        invoke('C3_release_material_1', C3, 'release_material', subject_id=subject_id(item.material))
                        invoke('C3_stop_conveying_1', C3, 'stop_conveying')
            with seq('seq_5'):
                invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                invoke('R2_move_to_pose_1', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target=R2.home))
            with seq('seq_6'):
                invoke('C2_transport_to_position_2', C2, 'transport_to_position', subject_id=subject_id(pallet.id), target=C2.exit)
