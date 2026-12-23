with process('S07', version='ac-declarative/0.4', devices='./device', task=production(carrier_template='Pallet', count=1, per_carrier={'block': 9}), goal='./task-spec.json'):
    with seq('seq_1'):
        with repeat('repeat_1', over=task.pallets, bind='pallet', limit=task.pallet_count):
            with seq('seq_2'):
                invoke('C3_transport_to_position_1', C3, 'transport_to_position', subject_id=subject_id(pallet.id), target=C3.load)
                with repeat('repeat_2', over=pallet.items, bind='item', limit=task.max_items_per_pallet):
                    with seq('seq_3'):
                        invoke('C2_transport_to_position_1', C2, 'transport_to_position', subject_id=subject_id(item.material), target=C2.pick)
                        invoke('R1_pick_and_place_1', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=item.material, source=C2.pick, target=item.target))
                        invoke('R1_move_to_pose_1', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                with seq('seq_4'):
                    invoke('C3_transport_to_position_2', C3, 'transport_to_position', subject_id=subject_id(pallet.id), target=C3.exit)
                    invoke('C3_release_material_1', C3, 'release_material', subject_id=subject_id(pallet.id))
                    invoke('C3_stop_conveying_1', C3, 'stop_conveying')
