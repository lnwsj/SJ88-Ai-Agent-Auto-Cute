"""Offline integration replay. The only provider-shaped response is a WAV from the previous real take."""
from pathlib import Path
import argparse,base64,hashlib,json,os,socket,sys
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[3]
SKILL=ROOT/'.agents/skills/sj88-chat-reels'
sys.path.insert(0,str(SKILL/'scripts'))
from chat_batch import start,load,save,sha
from voice_take import run,INTERACTIONS_ENDPOINT
from sj88_autocute.config import ApiKeyRing
stem='VID_20261130_203532'
def replay(batch):
    historical=ROOT/'output/batch_20261202_dip2_chat'
    original=ROOT/'input/nntv/dip2'/(stem+'.mp4')
    start(batch,original)
    sample=load(SKILL/'references/example.content.json')
    content=load(batch/'content.json')
    identity=content['clips'][stem]
    drafted={**sample['clips'][stem],**{k:identity[k] for k in ['input','source_sha256','duration']}}
    for call,at in zip(drafted['callouts'],[4.59,9.13,14.73]):
        call.update(start=at,end=round(at+1.75,2))
    content.update(extra_tokens=sample['extra_tokens'],pronunciation=sample['pronunciation'],clips={stem:drafted})
    save(batch/'content.json',content)
    cached=(historical/stem/'.cache'/stem/'voice_raw.wav').read_bytes()
    previous=load(ROOT/'docs/reports/dip2_chat_20261202_1000/api'/('chat_'+stem)/'response.json')
    assert hashlib.sha256(cached).hexdigest()==previous['audio_sha256']
    calls=[]
    def local_send(client,request,**kwargs):
        assert str(request.url)==INTERACTIONS_ENDPOINT and request.method=='POST'
        spoken=json.loads(request.content)['input'][0]['content'][0]['text']
        assert hashlib.sha256(spoken.encode()).hexdigest()==previous['text_sha256']
        calls.append(str(request.url))
        return httpx.Response(200,request=request,json={'status':'completed','steps':[{'type':'model_output','content':[{'type':'audio','mime_type':'audio/wav','data':base64.b64encode(cached).decode()}]}]})
    def reject_external(*args,**kwargs):
        raise RuntimeError('Network disabled in offline replay.')
    os.environ['HF_HUB_OFFLINE']='1'
    with patch.object(httpx.Client,'send',local_send),patch.object(socket.socket,'connect',reject_external),patch('sj88_autocute.config.parse_api_keys',return_value=['fixture']),patch.object(ApiKeyRing,'ordered_attempts',lambda self:[(0,'fixture')]):
        run(batch,stem,'new')
    assert len(calls)==1
    save(batch/'fixture-only.json',{'scope':'Historical take replay through a local HTTP transport double. Zero paid TTS. Never deliver as a fresh customer video.','recorded_wav_sha256':previous['audio_sha256'],'mock_requests':len(calls)})
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('batch',type=Path);args=parser.parse_args();replay(args.batch.resolve())
