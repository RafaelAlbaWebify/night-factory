"""Deterministic, advisory V9->V8.6 contract gap analysis. NEVER serializes executable workflows."""
from __future__ import annotations

MAX_STAGES=8
ROLES=('planner','developer','reviewer','writer','auditor')


def assess(plan):
    """Only inspect allowlisted V9 plan metadata; output advisory codes, never an executable recipe."""
    if not isinstance(plan,dict) or plan.get('schema') not in ('night-factory-v9-plan/1','night-factory-v9-plan/2','night-factory-v9-plan/3') or plan.get('execution_authorized') is not False or plan.get('target_queue') is not None:
        raise ValueError('PLAN_NOT_SAFE_FOR_REVIEW')
    stages=plan.get('stages')
    if not isinstance(stages,list) or not 1<=len(stages)<=12:
        raise ValueError('INVALID_STAGES')
    issues=[]
    def add(code, location, message, remedy):
        issues.append({'code':code,'scope':location,'message':message,'next_step':remedy})
    if len(stages)>MAX_STAGES:
        add('STAGE_LIMIT','plan',f'V8.6 admite como máximo {MAX_STAGES} etapas; este plan tiene {len(stages)}.','Agrupar o dividir el trabajo en planes más pequeños.')
    if not plan.get('input_files'):
        add('INPUT_FILES_MISSING','plan','V8.6 necesita entre 1 y 12 archivos de entrada reales, no descripciones de texto.','Preparar archivos de entrada inmutables en una zona de staging aislada; aún no implementada.')
    if plan.get('project_id')=='none':
        add('PROJECT_UNASSIGNED','plan','El plan todavía no identifica un proyecto.','Seleccionar un repositorio antes de considerar una ejecución.')
    stage_rows=[]
    seen=set()
    all_outputs=set()
    for i, stage in enumerate(stages):
        if not isinstance(stage,dict) or not isinstance(stage.get('id'),str):raise ValueError('INVALID_STAGE')
        ident=stage['id']
        if ident in seen:raise ValueError('DUPLICATE_STAGE')
        seen.add(ident)
        codes=[]
        # V9/2 adds reviewable typed metadata. Presence is not authority to execute.
        role=stage.get('role','')
        outputs=stage.get('typed_outputs',[])
        instructions=stage.get('instructions','')
        if role not in ROLES:
            add('ROLE_UNMAPPED',ident,'Falta rol de agente compatible.','Seleccionar un rol en el editor.');codes.append('ROLE_UNMAPPED')
        if not isinstance(outputs,list) or not 1<=len(outputs)<=8:
            add('OUTPUT_CONTRACT_MISSING',ident,'Faltan salidas tipadas (1–8 archivos).','Definir nombre y tipo de cada archivo de salida.');codes.append('OUTPUT_CONTRACT_MISSING')
        if not isinstance(instructions,str) or not 20<=len(instructions)<=10000:
            add('INSTRUCTIONS_UNVERIFIED',ident,'Las instrucciones necesitan entre 20 y 10.000 caracteres.','Completar las instrucciones de la etapa.');codes.append('INSTRUCTIONS_UNVERIFIED')
        if isinstance(outputs,list):
            for output in outputs:
                if isinstance(output,dict) and isinstance(output.get('name'),str):
                    if output['name'] in all_outputs:
                        add('OUTPUT_COLLISION',ident,'Hay un nombre de salida repetido entre etapas.','Asignar un nombre único a cada resultado.');codes.append('OUTPUT_COLLISION')
                    all_outputs.add(output['name'])
        if role=='developer' and not (isinstance(stage.get('validation'),dict) and stage['validation'].get('acceptance_file') in {x.get('name') for x in plan.get('input_files',[]) if isinstance(x,dict)}):
            add('ACCEPTANCE_SUITE_MISSING',ident,'V8.6 v4 exige una suite de aceptación independiente como entrada inmutable.','Preparar y verificar por separado un test_*.py de aceptación; sin ejecución.');codes.append('ACCEPTANCE_SUITE_MISSING')
        if isinstance(outputs,list) and any(o.get('name')=='validation.json' for o in outputs if isinstance(o,dict)):
            add('RESERVED_OUTPUT',ident,'validation.json es un resultado reservado de la validación.','Elegir otro nombre.');codes.append('RESERVED_OUTPUT')
        if len(stage.get('depends_on',[]))>1:
            add('DEPENDENCY_FANIN',ident,'La etapa depende de varias etapas; V8.6 procesa una lista ordenada de etapas.','Resolver dependencias y contratos de artefactos antes de transformar.');codes.append('DEPENDENCY_FANIN')
        stage_rows.append({'id':ident[:40],'index':i+1,'issues':codes})
    add('QUEUE_ADAPTER_MISSING','plan','Existe staging aislado para contratos lineales, pero no existe adaptador autorizado para publicar ni ejecutar trabajos.','Revisar el staging y completar la validación del motor antes de diseñar una publicación autorizada.')
    add('APPROVAL_NOT_GRANTED','plan','Guardar un plan V9 nunca autoriza su ejecución.','La autorización requerirá un flujo independiente y aún no implementado.')
    return {
        'schema':'night-factory-compatibility-report/1',
        'plan_id':plan.get('id','') if isinstance(plan.get('id'),str) else '',
        'engine':'night-factory-v8.6',
        'status':'NOT_EXECUTABLE',
        'advisory_only':True,
        'execution_authorized':False,
        'workflow_generated':False,
        'schema_version':plan.get('schema'),
        'issues':issues,
        'stages':stage_rows,
        'summary':{'stage_count':len(stages),'issues':len(issues),'stage_limit':MAX_STAGES}
    }
