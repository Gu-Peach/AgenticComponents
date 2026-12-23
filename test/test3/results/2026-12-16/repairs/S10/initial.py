with process('S10', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Bin', count=1), goal='./task-spec.json'):
    with repeat('repeat_1', over=task.pallets, bind='pallet', limit=task.pallet_count):
        with seq('seq_1'):
            with repeat('repeat_2', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                with par('par_1', join='all'):
                    with seq('seq_2'):
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=item.source, target=C1.place, grasp='grip'))
                        invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                    with seq('seq_3'):
                        invoke('C2_transport_to_exit_1', C2, 'transport_to_exit', subject_id=subject_id(item.material))
                        invoke('C2_release_material_1', C2, 'release_material', subject_id=subject_id(item.material))
                        invoke('C2_stop_conveying_1', C2, 'stop_conveying')
