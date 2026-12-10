import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

WORKFLOW = json.loads(Path('workspace/templates/Telegram_Prompt_Automation_Standalone.json').read_text())
NODES = {n['name']: n for n in WORKFLOW['nodes']}
MODEL = 'deepseek-v4-1-flash-1017'


def execute(name, item=None, upstream=None, history=None, items=None):
    if not shutil.which('node'):
        pytest.skip('Node required for executable Code-node tests')
    payload = {'code': NODES[name]['parameters']['jsCode'], 'item': item or {}, 'upstream': upstream or {},
               'state': {'contentStudioHistory': history or []}, 'items': items}
    script = r'''const fs=require('fs');const p=JSON.parse(fs.readFileSync(0,'utf8'));
const fn=new Function('$input','$','$getWorkflowStaticData','$json',p.code);
try {const output=fn({first:()=>({json:p.item}),all:()=>p.items||[{json:p.item}]},
 name=>({first:()=>({json:p.upstream[name]})}),()=>p.state,p.item);
 process.stdout.write(JSON.stringify({output,state:p.state}));}
catch(e){process.stdout.write(JSON.stringify({error:e.message}));}'''
    result = subprocess.run(['node', '-e', script], input=json.dumps(payload), text=True,
                            capture_output=True, check=True, timeout=10)
    return json.loads(result.stdout)


def config(**updates):
    values = {p['name']: p['value'] for p in NODES['PROMPT - edit here']['parameters']['assignments']['assignments']}
    return {**values, 'triggerSource': 'manual', **updates}


def plan(**updates):
    result = execute('Plan activity and check history', config(**updates))
    assert 'error' not in result, result
    return result['output'][0]['json']


def response(topic='Ordering food politely', model=MODEL, **updates):
    draft = {'topic': topic, 'messages': [
        {'title': 'Lesson', 'sections': [{'heading': 'Phrases', 'text': 'Could I have some water?'}]},
        {'title': 'Practice', 'sections': [{'heading': 'تمرین', 'text': 'یک جمله بساز.'}]},
    ]}
    draft.update(updates)
    return {'model': model, 'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(draft)}}]}


def validate(r=None, p=None):
    return execute('Validate and format Telegram', r or response(), {'Plan activity and check history': p or plan()})


def test_standalone_has_direct_provider_and_native_telegram_no_bridge():
    text = json.dumps(WORKFLOW)
    assert 'http://bot-api' not in text and '/v1/preview' not in text and '127.0.0.1:8080' not in text
    http = NODES['Coarena - exact model']
    assert http['parameters']['url'] == 'https://coarena.ai/api/v1/chat/completions'
    assert http['parameters']['genericAuthType'] == 'httpHeaderAuth'
    assert http['retryOnFail'] is False
    telegram = NODES['Telegram - send message']
    assert telegram['type'] == 'n8n-nodes-base.telegram'
    assert telegram['parameters']['additionalFields'] == {'parse_mode': 'HTML', 'appendAttribution': False}
    assert telegram['retryOnFail'] is False
    assert all('credentials' not in node for node in WORKFLOW['nodes'])
    assert WORKFLOW['active'] is False and WORKFLOW['settings']['timezone'] == 'Asia/Tehran'


def test_manual_defaults_to_preview_but_schedule_publishes():
    assert plan()['mode'] == 'preview'
    assert plan(triggerSource='schedule')['mode'] == 'send'
    assert plan(manualMode='send')['mode'] == 'send'


@pytest.mark.parametrize('updates', [{'chatId': ''}, {'chatId': '-123'}, {'activityId': '../x'},
                                    {'activityPrompt': 'tiny'}, {'messageCount': 0}, {'messageCount': 6},
                                    {'messageCount': '2'}, {'manualMode': 'bad'}])
def test_invalid_config_rejected_before_provider(updates):
    assert 'error' in execute('Plan activity and check history', config(**updates))


def test_successful_active_history_skips_same_activity_date_before_ai():
    p = plan(triggerSource='schedule')
    entry = {'activityId': p['activityId'], 'chatId': p['chatId'], 'date': p['date'], 'topic': 'Existing'}
    result = execute('Plan activity and check history', config(triggerSource='schedule'), history=[entry])
    assert result['output'][0]['json']['alreadyDelivered'] is True
    result = execute('Plan activity and check history', config(activityId='other', triggerSource='schedule'), history=[entry])
    assert result['output'][0]['json']['alreadyDelivered'] is False
    result = execute('Plan activity and check history', config(manualMode='preview'), history=[entry])
    assert result['output'][0]['json']['alreadyDelivered'] is False


def test_template_variables_replaced_and_model_request_is_pinned():
    p = plan(activityPrompt='Prepare a writing task {{task}} for {{date}}. No invented sources.')
    assert '{{date}}' not in p['prompt'] and '{{task}}' not in p['prompt']
    request = execute('Build Coarena request', p)['output'][0]['json']['request']
    assert request['model'] == MODEL
    assert request['response_format'] == {'type': 'json_object'}
    assert p['prompt'] in request['messages'][1]['content']
    assert '\nACTIVITY BRIEF\n' in request['messages'][1]['content']


def test_all_generated_messages_validated_and_formatted_before_any_send():
    result = validate()['output'][0]['json']
    assert len(result['messages']) == 2
    assert result['messages'][0]['html'].startswith('<b>Lesson</b>')
    assert result['messages'][0]['plain'].count('\n') >= 3
    assert 'می' not in result['messages'][0]['html']
    items = execute('Prepare Telegram items', result)['output']
    assert len(items) == 2
    assert items[0]['json']['text'] == result['messages'][0]['html']


def test_provider_fallback_incomplete_or_malformed_json_is_rejected():
    for r in [response(model='other'), {'model': MODEL, 'choices': []},
              {'model': MODEL, 'choices': [{'finish_reason': 'length', 'message': {'content': '{}'}}]},
              {'model': MODEL, 'choices': [{'finish_reason': 'stop', 'message': {'content': 'not json'}}]}]:
        assert 'error' in validate(r)


def test_html_is_escaped_and_long_messages_not_split_or_sent():
    r = response()
    content = json.loads(r['choices'][0]['message']['content'])
    content['messages'][0]['sections'][0]['text'] = '<script>bad</script> & A < B'
    r['choices'][0]['message']['content'] = json.dumps(content)
    html = validate(r)['output'][0]['json']['messages'][0]['html']
    assert '<script>' not in html and '&lt;script&gt;' in html and '&amp;' in html
    content['messages'][1]['sections'][0]['text'] = '🧩' * 2000
    r['choices'][0]['message']['content'] = json.dumps(content)
    assert 'error' in validate(r)


def test_repeated_topic_normalized_for_english_and_persian():
    for topic, previous in [('Ordering food politely!', 'ORDERING FOOD POLITELY'), ('تمرین گرامر!', 'تمرین گرامر')]:
        p = plan()
        p['recentTopics'] = [previous]
        assert 'error' in validate(response(topic=topic), p)


def test_bad_message_count_or_section_schema_rejected():
    for update in [{'messages': []}, {'messages': [None, None]}, {'messages': [
        {'title': 'one', 'sections': []}, {'title': 'two', 'sections': []}]}]:
        assert 'error' in validate(response(**update))


def test_receipt_records_history_only_after_all_telegram_results():
    draft = validate()['output'][0]['json']
    upstream = {'Validate and format Telegram': draft}
    receipts = [{'json': {'message_id': n, 'chat': {'id': int(draft['chatId'])}}} for n in (11, 12)]
    result = execute('Record successful delivery', upstream=upstream, items=receipts)
    assert result['output'][0]['json']['sent'] == 2
    assert result['state']['contentStudioHistory'][0]['topic'] == draft['topic']
    assert 'error' in execute('Record successful delivery', upstream=upstream, items=receipts[:1])
    broken = copy.deepcopy(receipts)
    broken[0]['json']['chat']['id'] = 999
    assert 'error' in execute('Record successful delivery', upstream=upstream, items=broken)


def test_graph_never_routes_preview_or_duplicate_to_sender():
    assert 'Preview - no messages sent' not in WORKFLOW['connections']
    assert 'Skip completed activity' not in WORKFLOW['connections']
    names = set(NODES)
    for source, connection in WORKFLOW['connections'].items():
        assert source in names
        for branch in connection['main']:
            assert all(edge['node'] in names for edge in branch)
