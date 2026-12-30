"""Conservative delta inventory; no handler is automatically deemed a complete rule."""
import csv,json
from collections import Counter
from bblab import force_extra as fx,gadgets_extra as gx,talent_effects as te,gear
from bblab.builds import profile,MILESTONES,PREGENS
from pathlib import Path

enemy_names={'Dodge','Thermal Detonator','Hold the Line!','Aim','Thermal Detonator (Demolitions)','Demolition Bolts','Targeting Feed','Breaching Vehicle','Crush Obstacle','Auxiliary Blaster','Forward Observation','Fall Back!','Commander — Tactical Repositioning'}
class_names={'Focus','Agile Ward','Defensive Ward','Improved Focus','Saber Ward','Synergy','Balance Thresholds','Power Redistribution','Gadget Sequence','Emergency Vent','Weaponized Venting'}
counts={}
for section in ('enemy','class','ability_catalogue','equipment','style','talent'):
    with open(section+'_coverage.csv',newline='') as f:
        r=csv.DictReader(f);fields=r.fieldnames;rows=list(r)
    changes=0
    for row in rows:
        matched=False
        if section=='enemy':matched=row['ability'] in enemy_names
        if section=='class':matched=row['feature'] in class_names
        if section=='ability_catalogue':matched=row['name'] in (fx.SUPPORTED if row['category']=='Force' else gx.SUPPORTED)|({'Energy Absorption'} if row['category']=='Force' else set())
        if section=='equipment':matched=row['name'] in {v['name'] for k,v in gear.ARMOR_MODS.items() if k in gear.ARMOR_SUPPORTED}
        if section=='style':matched=row['name'] in ('Grenadier','Brawler','Flanker')
        if section=='talent':matched=row['id'] in te.SUPPORTED
        if matched:
            changes+=1;row['coverage']='partial / needs audit' if section=='talent' else 'partial'
            if 'notes' in row:row['notes']='Alpha 4 explicit handler/effect subset; full source clauses and interactions not certified. See ALPHA4.md.'
    with open('alpha4_'+section+'_coverage.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    counts[section]={'entries':len(rows),'updated_entries':changes,'coverage':dict(Counter(r['coverage'] for r in rows))}
profiles=[profile(s,'p',(5,5,0),lv,a)[1] for s in PREGENS for lv in MILESTONES for a in ('generalist','combat','utility')]
assert len(profiles)==336
Path('alpha4_build_profiles.json').write_text(json.dumps(profiles,indent=2)+'\n')
Path('alpha4_coverage_summary.json').write_text(json.dumps(counts,indent=2)+'\n')
print(json.dumps(counts,indent=2))
