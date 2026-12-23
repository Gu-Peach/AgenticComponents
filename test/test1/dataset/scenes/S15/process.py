# 车身到位后安装车顶架。两处焊点均完成且三臂回位后整车出线。
with process('S15', version='ac-declarative/0.4', devices='./device', goal='./task-spec.json',
             task=production(jobs=[{'material':'Shell','input':'C1.entry','target':'C2.exit'},
                                   {'material':'Roof','input':'Rack.pick','target':'C2.dock'}], pallets=[])):
    with seq('build_body'):
        invoke('dock_shell', C2, 'transport_to_position', subject_id=subject_id(Shell), target=C2.dock)
        invoke('fit_roof', R1, 'pick_and_place', payload=payload('R1.pick_and_place', material=Roof, source=Rack.pick, target=C2.dock, grasp='grip'))
        invoke('withdraw_loader', R1, 'move_to_pose', payload=payload('R1.move_to_pose', target=R1.home))
        with par('weld_roof_joints', join='all'):
            invoke('weld_infeed', R2, 'process_material', payload=payload('R2.process_material', material=Roof, station=C2.dock, tool='electrode', process='infeed_seam'))
            invoke('weld_outfeed', R3, 'process_material', payload=payload('R3.process_material', material=Roof, station=C2.dock, tool='electrode', process='outfeed_seam'))
        invoke('convey_assembly', C2, 'transport_to_position', subject_id=subject_id(Shell), target=C2.exit)
        invoke('deliver_assembly', C2, 'release_material', subject_id=subject_id(Shell))
