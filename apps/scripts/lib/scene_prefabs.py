"""Expand finite runtime identities from one authored carrier/material prototype pair."""
import copy

def instance_signals(device, prototype, instance):
    for name,port in device.get('signal_bindings',{}).items():port['logical_signal']=instance+'/'+name
    conditions={}
    for key,condition in device.get('condition_bindings',{}).items():
        new_key=instance+key[len(prototype):] if key.startswith(prototype+'/') else key
        for field in ('signals','feedback_signals','command_signals'):
            condition[field]=[instance+p[len(prototype):] if p.startswith(prototype+'/') else p for p in condition.get(field,[])]
        conditions[new_key]=condition
    device['condition_bindings']=conditions

def expand_prefabs(ir, authored):
    request=ir['task'].get('prefab_request')
    if request is None:
        devices=dict(authored)
        prototypes=set()
        ordered_parts = {(j.get('prototype'), j['material']) for j in ir['task'].get('jobs', [])}
        for ordinal,job in enumerate(ir['task'].get('jobs',[]),1):
            if 'prototype' not in job:continue
            template=authored.get(job['prototype']);id=job['material']
            if not template or template.get('asset_kind')!='material_prefab' or id in devices:raise ValueError('Invalid finite material prototype')
            item=copy.deepcopy(template);item.update(instance_id=id,asset_kind='runtime_material',prototype_ref=job['prototype'])
            if 'assembly_members' in job:
                mapping = job['assembly_members']
                spec = item['contract']['type_specific_contract'].get('assembly')
                if not isinstance(mapping, dict) or not spec or mapping.get(job['prototype']) != id:
                    raise ValueError('Invalid assembly prototype binding: ' + id)
                expected = {job['prototype'], *(m['material'] for m in spec['members'])}
                if set(mapping) != expected or any((role, part) not in ordered_parts for role, part in mapping.items()):
                    raise ValueError('Assembly member differs from its ordered prototype: ' + id)
                for member in spec['members']:
                    member['material'] = mapping[member['material']]
                    if 'match' in member:
                        match = member['match']
                        match['other_material'] = mapping[match['other_material']]
            item['creation_policy']='clone_on_admission' if job['prototype'] in prototypes else 'adopt_existing_glb'
            item['node_binding']['status']='prototype' if job['prototype'] in prototypes else 'bound'
            item['subject_id']=ordinal
            instance_signals(item,job['prototype'],id)
            devices[id]=item;prototypes.add(job['prototype'])
        return devices
    template=authored.get(request['carrier_template'])
    if template is None or template.get('asset_kind')!='carrier_prefab':raise ValueError('Unknown carrier template')
    if template['prefab']['kind']=='empty_carrier':
        if 'per_carrier' in request and not isinstance(request['per_carrier'],dict):
            raise ValueError('Per-carrier quantities require a category/count map')
        return expand_empty_carriers(ir,authored,template,request['count'],request.get('per_carrier'))
    if 'per_carrier' in request:
        raise ValueError('Per-carrier loading quantities require an empty carrier')
    count=request['count'];slots=template['prefab']['slots']
    if type(count)is not int or not 1<=count<=10000 or not slots or count*len(slots)>10000:raise ValueError('Invalid finite prefab production')
    devices=dict(authored);pallets=[]
    for batch in range(1,count+1):
        id=f'P{batch:02d}'
        if id in devices:raise ValueError('Generated carrier identity collides with authored device')
        carrier=copy.deepcopy(template);carrier['instance_id']=id;carrier['asset_kind']='runtime_carrier'
        carrier['subject_id']=count*len(slots)+batch
        instance_signals(carrier,template['instance_id'],id)
        carrier['prototype_ref']=request['carrier_template'];carrier['creation_policy']='adopt_existing_glb' if batch==1 else 'clone_on_admission'
        carrier['node_binding']['status']='bound' if batch==1 else 'prototype'
        # Preserve unoccupied, authored destinations as well as the load's initial slots.
        carrier['locations']={id+key[len(template['instance_id']):]:{**loc, 'owner':id}
            for key,loc in template['locations'].items()
            if key.startswith(template['instance_id']+'.') and loc.get('frame')=='carrier_local_m'}
        items=[]
        for ordinal,slot in enumerate(slots,1):
            name=f'M{batch:02d}_{ordinal:02d}'
            material=authored.get(slot['material_template'])
            if material is None or material.get('asset_kind')!='material_prefab':raise ValueError('Unknown material template')
            if name in devices:raise ValueError('Generated material identity collision')
            category=slot['appearance']['semantic_category']
            processing=material['contract']['type_specific_contract'].get('processing',{})
            if not isinstance(category,str) or not category.strip() or (
                category not in ('A','B') and category!=processing.get('initial_state')
                and category!=material.get('material_category')):
                raise ValueError('Work allocation is not confirmed')
            item=copy.deepcopy(material);item['instance_id']=name;item['asset_kind']='runtime_material';item['prototype_ref']=slot['material_template']
            item['subject_id']=(batch-1)*len(slots)+ordinal
            instance_signals(item,material['instance_id'],name)
            item['creation_policy']=carrier['creation_policy'];item['node_binding']['status']='bound' if batch==1 else 'prototype'
            item['node_binding']['node_indices']=[slot['source_node']['index']];item['node_binding']['root']=slot['source_node']
            item['node_binding']['owned_mesh_indices']=slot['source_mesh_indices']
            item['contract']['asset']['root_node_index']=slot['source_node']['index']
            item['contract']['asset']['root_node_name']=slot['source_node']['name']
            item['geometry']=slot['source_world'];item['appearance']=slot['appearance'];item['initial_support']=id
            devices[name]=item
            location=id+'.'+slot['id'];carrier['locations'][location]={**template['locations'][template['instance_id']+'.'+slot['id']],'owner':id}
            items.append({'material':name,'category':category,'source':location,'visual_variant':slot['appearance']['visual_variant']})
        carrier['initial_inventory']={'contents':[i['material'] for i in items],'source':'finite prefab request','status':'existing' if batch==1 else 'not_instantiated_until_admitted'}
        devices[id]=carrier;pallets.append({'id':id,'items':items,'prototype_ref':request['carrier_template']})
    ir['task'].update(jobs=[],pallets=pallets,material_count=count*len(slots),pallet_count=count,job_count=0,max_items_per_pallet=len(slots))
    return devices

def expand_empty_carriers(ir, authored, template, count, quantities=None):
    """A loading manifest describes future deliveries, never initial occupancy."""
    capacity = template['prefab']['slots']
    slots = capacity
    if quantities is not None:
        if not isinstance(quantities, dict) or not quantities or any(type(k) is not str or type(n) is not int or n < 0 for k,n in quantities.items()):
            raise ValueError('Per-carrier quantities must specify nonnegative integer counts')
        categories = {s['category'] for s in capacity}
        if set(quantities) - categories or any(n > sum(s['category'] == k for s in capacity) for k,n in quantities.items()):
            raise ValueError('Per-carrier quantities exceed compatible slot capacity')
        remaining = quantities.copy()
        slots = []
        for slot in capacity:
            category = slot['category']
            if remaining.get(category, 0) > 0:
                slots.append(slot)
                remaining[category] -= 1
        if len(slots) != len(capacity) and template.get('parameters', {}).get('allow_partial_load') is False:
            raise ValueError('Carrier does not permit partial loading')
    if len({s['id'] for s in capacity}) != len(capacity):
        raise ValueError('Duplicate carrier slot')
    if type(count) is not int or count < 1 or not slots or len(slots)*count > 10000 or len({s['id'] for s in slots}) != len(slots):
        raise ValueError('Invalid empty-carrier loading manifest')
    categories = {s['category'] for s in slots}
    for slot in slots:
        support = template['locations'].get(template['instance_id']+'.'+slot['id'], {}).get('support_layer')
        if support != 'deck' and support not in categories:
            raise ValueError('No allocated support layer for carrier slot: '+slot['id'])
    devices = dict(authored)
    adopted = set()
    pallets = []
    def instantiate(prototype, identity, kind, subject):
        if identity in devices:
            raise ValueError('Duplicate production identity: '+identity)
        obj = copy.deepcopy(prototype)
        source = prototype['instance_id']
        first = source not in adopted
        obj.update(instance_id=identity, asset_kind=kind, prototype_ref=source,
                   creation_policy='adopt_existing_glb' if first else 'clone_on_admission', subject_id=subject)
        obj['node_binding']['status'] = 'bound' if first else 'prototype'
        instance_signals(obj,source,identity)
        adopted.add(source)
        devices[identity] = obj
        return obj
    for number in range(1,count+1):
        pallet = f'P{number:02d}'
        carrier = instantiate(template,pallet,'runtime_carrier',count*len(slots)+number)
        carrier['locations'] = {}
        for slot in capacity:
            origin = template['instance_id']+'.'+slot['id']
            if origin not in template['locations'] or template['locations'][origin].get('frame')!='carrier_local_m':
                raise ValueError('Missing carrier-local loading target: '+origin)
            carrier['locations'][pallet+'.'+slot['id']] = {**template['locations'][origin], 'owner':pallet}
        carrier['initial_inventory'] = {'contents':[]}
        items = []
        for ordinal, slot in enumerate(slots,1):
            prototype = authored.get(slot['material_template'])
            if not prototype or prototype.get('asset_kind') != 'material_prefab':
                raise ValueError('Unknown loading material prototype')
            sources = slot.get('source_devices')
            if sources is not None and (not isinstance(sources, list) or not sources or not all(isinstance(s,str) for s in sources)):
                raise ValueError('Alternating sources must declare an ordered list of device IDs')
            feeder = authored.get(sources[(number-1) % len(sources)] if sources else slot['source_device'])
            if not feeder or feeder['contract']['device_type']!='material_source_station' or feeder['parameters']['product_spec']!=prototype['instance_id']:
                raise ValueError('Invalid material supply binding')
            identity = f'M{number:02d}_{ordinal:02d}'
            obj = instantiate(prototype,identity,'runtime_material',(number-1)*len(slots)+ordinal)
            obj['initial_supply'] = feeder['instance_id']
            target = pallet+'.'+slot['id']
            items.append({'material':identity,'category':slot['category'],'target':target})
        pallets.append({'id':pallet,'prototype_ref':template['instance_id'],'items':items})
    ir['task'].update(jobs=[],job_count=0,pallets=pallets,pallet_count=count,
                      material_count=count*len(slots),max_items_per_pallet=len(slots))
    return devices
