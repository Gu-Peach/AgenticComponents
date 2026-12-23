with process('S01', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=3), goal='./task-spec.json'):
    with seq('main_process'):
        with repeat('pallet_loop', over=task.pallets, bind='pallet', limit=task.pallet_count):
            with seq('dock_sequence'):
                invoke('feed_pallet', F1, 'present_material')
                invoke('transport_c1_entry', C1, 'transport_to_position', subject_id=pallet.id, target='C1.entry')
                invoke('convey_c1_exit', C1, 'transport_to_exit', subject_id=pallet.id)
                invoke('release_c1', C1, 'release_material', subject_id=pallet.id)
                invoke('transport_c2_entry', C2, 'transport_to_position', subject_id=pallet.id, target='C2.entry')
                invoke('dock_c2_sorting', C2, 'transport_to_position', subject_id=pallet.id, target='scene.sorting')
            with par('sorting_parallel', join='all'):
                with repeat('gray_items_loop', over=select(pallet.items, category='A'), bind='item', limit=task.max_items_per_pallet):
                    with seq('process_gray_item'):
                        invoke('pick_gray_r1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=item.source, target='C4.entry'))
                        invoke('move_gray_c4_pos', C4, 'transport_to_position', subject_id=item.material, target='C4.belt')
                        invoke('move_gray_c4_exit', C4, 'transport_to_exit', subject_id=item.material)
                        invoke('deliver_gray_c4', C4, 'release_material', subject_id=item.material)
                        invoke('stop_c4', C4, 'stop_conveying')
                with repeat('brown_items_loop', over=select(pallet.items, category='B'), bind='item', limit=task.max_items_per_pallet):
                    with seq('process_brown_item'):
                        invoke('pick_brown_r2', R2, 'pick_and_place', payload=payload('R2.pick_and_place', material=item.material, source=item.source, target='C3.entry'))
                        invoke('move_brown_c3_pos', C3, 'transport_to_position', subject_id=item.material, target='C3.belt')
                        invoke('move_brown_c3_exit', C3, 'transport_to_exit', subject_id=item.material)
                        invoke('deliver_brown_c3', C3, 'release_material', subject_id=item.material)
                        invoke('stop_c3', C3, 'stop_conveying')
            with seq('clear_arms'):
                invoke('home_r1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target='R1.home'))
                invoke('home_r2', R2, 'move_to_pose', payload=payload('R2.move_to_pose', target='R2.home'))
            with seq('exit_sequence'):
                invoke('move_empty_pallet_out', C2, 'transport_to_exit', subject_id=pallet.id)
                invoke('deliver_empty_pallet', C2, 'release_material', subject_id=pallet.id)
