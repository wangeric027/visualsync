import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

test('offline import, synchronized preview, adjusted approval, export and reopen',async({page})=>{
  const context=JSON.parse(readFileSync('test-context.json','utf8'));
  await page.addInitScript(c=>{(window as any).__VISUALSYNC_CONNECTION__=c},context);
  await page.goto('/');
  await page.getByRole('button',{name:'New project',exact:true}).click();
  await page.getByLabel('Project folder',{exact:true}).fill(context.root+'/project');
  await page.getByLabel('Video folder',{exact:true}).fill(context.root+'/media');
  await page.getByLabel('Audio folder',{exact:true}).fill(context.root+'/media');
  await page.getByLabel('Speech models folder',{exact:true}).fill(context.root+'/models');
  await page.getByRole('button',{name:'Create and import'}).click();
  await expect(page.getByText('6 files imported')).toBeVisible();
  await page.getByRole('button',{name:/positive.mkv/}).click();
  await page.getByLabel('External audio').selectOption({label:'positive.wav'});
  await page.getByLabel('Offset in milliseconds').fill('250');
  await expect(page.getByText('Draft saved', {exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:/positive.mkv/})).toContainText('Draft');
  await expect(page.getByRole('button',{name:'Export approved pair'})).toBeDisabled();
  await page.getByRole('button',{name:'Prepare preview'}).click();
  const video=page.locator('video');
  await expect(video).toHaveAttribute('src',/media\//);
  await video.evaluate(async(el:HTMLVideoElement)=>{await el.play();el.pause();el.currentTime=.5});
  await expect(page.getByLabel('Aligned audio waveform')).toBeVisible();
  await page.getByRole('button',{name:'Approve pair',exact:true}).click();
  await expect(page.getByText('Approval saved', {exact:true})).toBeVisible();
  await page.getByLabel('Export destination',{exact:true}).fill(context.root+'/synchronized.mkv');
  await page.getByRole('button',{name:'Export approved pair'}).click();
  await expect(page.getByText('Export verified', {exact:true})).toBeVisible();
  await page.reload();
  await page.getByRole('button',{name:/positive.mkv/}).click();
  await page.getByLabel('External audio').selectOption({label:'positive.wav'});
  await expect(page.getByLabel('Offset in milliseconds')).toHaveValue('250');
  await expect(page.getByText('Approved', {exact:true}).first()).toBeVisible();
  await page.getByLabel('Offset in milliseconds').fill('-250');
  await expect(page.getByText('Draft saved', {exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Export approved pair'})).toBeDisabled();
  await page.getByRole('button',{name:'Reject pair'}).click();
  await expect(page.getByText('Rejected', {exact:true}).first()).toBeVisible();
  await page.getByRole('button',{name:'Return to review'}).click();
  await expect(page.getByText('Draft', {exact:true}).first()).toBeVisible();
  await page.getByLabel('Offset in milliseconds').fill('250.125');
  await page.getByRole('button',{name:/negative.mkv/}).click();
  await page.getByRole('button',{name:/positive.mkv/}).click();
  await page.getByLabel('External audio').selectOption({label:'positive.wav'});
  await expect(page.getByLabel('Offset in milliseconds')).toHaveValue('250.125');
  await page.getByRole('button',{name:/Analyze batch/}).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByRole('button',{name:'Approve pair',exact:true})).toBeEnabled();
  await page.screenshot({path:'test-results/review-workspace.png',fullPage:true});
});

async function freshProject(page:any,request:any,name:string){
  const context=JSON.parse(readFileSync('test-context.json','utf8'));
  const headers={Authorization:'Bearer '+context.token};
  const project=context.root+'/'+name;
  const response=await request.post(context.url+'/project',{headers,data:{directory:project,videos:context.root+'/media',audio:context.root+'/media',models:context.root+'/models'}});
  expect(response.ok()).toBeTruthy();
  await request.post(context.url+'/jobs/import',{headers,data:{}});
  await expect.poll(async()=> (await (await request.get(context.url+'/state',{headers})).json()).job.status).toBe('complete');
  await page.addInitScript((c:any)=>{(window as any).__VISUALSYNC_CONNECTION__=c},context);
  await page.goto('/');
  return {...context,headers,project};
}

test('preparing previews preserves approved and rejected decisions',async({page,request})=>{
  await freshProject(page,request,'preview-decisions');
  await page.getByRole('button',{name:/positive.mkv/}).click();
  await page.getByLabel('External audio').selectOption({label:'positive.wav'});
  await page.getByLabel('Offset in milliseconds').fill('250');
  await expect(page.getByText('Draft saved',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Approve pair',exact:true}).click();
  await expect(page.getByText('Approval saved',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Prepare preview'}).click();
  await expect(page.locator('video')).toHaveAttribute('src',/media\//);
  await expect(page.locator('.status')).toHaveText('Approved');
  await page.getByRole('button',{name:'Reject pair'}).click();
  await expect(page.locator('.status')).toHaveText('Rejected');
  await page.getByRole('button',{name:'Prepare preview'}).click();
  await expect(page.getByText('Preview ready',{exact:true})).toBeVisible();
  await expect(page.locator('.status')).toHaveText('Rejected');
});

test('refresh reconciles selected source identity and discards the previous proxy',async({page,request})=>{
  const context=await freshProject(page,request,'reindexed-sources');
  await page.getByRole('button',{name:/positive.mkv/}).click();
  await page.getByLabel('External audio').selectOption({label:'positive.wav'});
  await page.getByLabel('Offset in milliseconds').fill('250');
  await expect(page.getByText('Draft saved',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Prepare preview'}).click();
  await expect(page.locator('video')).toHaveAttribute('src',/media\//);
  const {copyFileSync,unlinkSync}=await import('node:fs');
  const inserted=context.root+'/media/aaa.mkv';
  copyFileSync(context.root+'/media/positive.mkv',inserted);
  try{
    await page.getByRole('button',{name:'Refresh folders'}).click();
    await expect(page.getByText('7 files imported',{exact:true})).toBeVisible();
    await expect(page.locator('.review-main h2')).toHaveText('positive.mkv');
    await expect(page.locator('video')).toHaveCount(0);
    await expect(page.getByLabel('Offset in milliseconds')).toHaveValue('250');
    await expect(page.getByLabel('External audio').locator('option:checked')).toHaveText('positive.wav');
  }finally{unlinkSync(inserted)}
});

test('new analysis loads the first selected take proposal without a manual click',async({page,request})=>{
  const context=await freshProject(page,request,'new-proposal');
  await expect(page.locator('.review-main h2')).toHaveText('negative.mkv');
  await expect(page.getByLabel('Offset in milliseconds')).toHaveValue('0');
  // Seed a completed analysis boundary, using the real imported assets and store.
  // This test exercises UI reconciliation, not model prediction accuracy.
  const {execFileSync}=await import('node:child_process');
  execFileSync('../../.venv/bin/python',['-c',`
import json,sys
from pathlib import Path
from visualsync.storage import AssetStore
with AssetStore(Path(sys.argv[1])/'project.sqlite3') as s:
 row=s.connection.execute('SELECT results FROM runs ORDER BY rowid DESC LIMIT 1').fetchone()
 result=json.loads(row[0]); assets=result['assets']
 v=next(a for a in assets if a['path'].endswith('negative.mkv'))
 a=next(a for a in assets if a['path'].endswith('negative.wav'))
 result.update(run_id=s.start_run('test-analysis'),method='batch',predictions=[{'video_id':v['id'],'audio_id':a['id'],'offset':'-1/4','status':'proposed','method':'speech-batch-v1'}],pair_evidence=[{'video_id':v['id'],'audio_id':a['id'],'status':'proposed','slate':{'visual_events':[{'first_closed':'1/2'}]}}])
 s.finish_run(result['run_id'],result)
`,context.project]);
  await expect(page.getByLabel('Offset in milliseconds')).toHaveValue('-250');
  const take=page.getByRole('button',{name:/negative.mkv/});
  await expect(take).toContainText('negative.wav');
  await expect(take).toContainText('-250 ms');
  await expect(take).toContainText('3.00 s');
  await expect(take).toContainText('Uncalibrated');
  await page.getByRole('button',{name:'Prepare preview'}).click();
  await expect(page.locator('svg [data-evidence="slate"]')).toHaveCount(1);
  await page.getByRole('button',{name:'Reject pair'}).click();
  await expect(take).toContainText('Rejected');
  await expect(page.locator('.bottom-panels>div').first()).toContainText('negative.wav');
});

test('interrupted operations are visible after reopening the project',async({page,request})=>{
  const context=await freshProject(page,request,'interrupted-operation');
  const {writeFileSync}=await import('node:fs');
  writeFileSync(context.project+'/job.json',JSON.stringify({id:'interrupted-export',kind:'export',status:'running'}));
  await request.post(context.url+'/project',{headers:context.headers,data:{directory:context.project}});
  await page.reload();
  await expect(page.getByRole('alert')).toContainText(/export/i);
  await expect(page.getByRole('alert')).toContainText(/interrupted/i);
});
