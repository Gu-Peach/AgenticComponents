# 料箱固定；按箱内已装载的实际模型节点逐件取料，放到短带后经联动长带送出。
with process('S10', version='ac-declarative/0.4', devices='./device',
             task=production(carrier_template='Bin', count=1), goal='./task-spec.json'):
    with repeat('bins', over=task.pallets, bind='bin', limit=task.pallet_count):
        with repeat('empty_bin', over=bin.items, bind='part', limit=task.max_items_per_pallet):
            with seq('transfer_one'):
                invoke('grasp_to_belt', R1, 'pick_and_place',
                       payload=payload('R1.pick_and_place', material=part.material, source=part.source,
                                       target=C1.place, grasp='grip'))
                invoke('clear_line', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
                invoke('convey_piston', C2, 'transport_to_exit', subject_id=subject_id(part.material))
                invoke('handoff_piston', C2, 'release_material', subject_id=subject_id(part.material))
                invoke('stop_line', C2, 'stop_conveying')
