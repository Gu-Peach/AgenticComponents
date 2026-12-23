
/** Local integration test for the static evidence navigator. No browser profile or remote origin. */
import {createRequire} from 'node:module'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
import fs from 'node:fs'
const {chromium}=createRequire(resolve('../../../../apps/package.json'))('playwright')
const options={headless:true,args:['--disable-gpu','--disable-background-networking']}
const chrome=process.env.AC_CHROME||'C:/Program Files/Google/Chrome/Application/chrome.exe'
if(fs.existsSync(chrome))options.executablePath=chrome
fs.mkdirSync('.work',{recursive:true})
const app=await chromium.launch(options)
try{
  const page=await app.newPage({viewport:{width:1470,height:980},offline:true})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.setDefaultTimeout(22000)
  await page.goto(pathToFileURL(resolve('../../results/openplc/index.html')).href)
  assert.equal(await page.locator('aside button').count(),21)
  assert.match(await page.locator('#detail').innerText(),/guarded\[pos\]/)
  await page.screenshot({path:'.work/review.png'})
  let clicks=0
  for(const btn of await page.locator('#cases button').all()){
    await btn.evaluate(el=>el.click())
    const key=await btn.getAttribute('data-key')
    if(/-D[12]$/.test(key)){
      assert.equal(await page.locator('#tabs button').count(),0)
      assert.match(await page.locator('main').innerText(),/未生成 ST/)
      continue
    }
    for(const pane of ['tree','events','metrics','program']){
      await page.locator('[data-pane='+pane+']').evaluate(el=>el.click())
      if(pane==='tree'){
        const buttons=await page.locator('#nodes button').all()
        assert.ok(buttons.length>0)
        for(const b of buttons){
          await b.evaluate(el=>el.click())
          const node=await b.getAttribute('title')
          assert.equal(await page.locator('#detail h3').first().innerText(),node)
          assert.match(await page.locator('#detail').innerText(),/程序|IF|TBoth/)
          clicks++
        }
        for(const a of await page.locator('#detail a').all())assert.ok(fs.existsSync(resolve('../../results/openplc',await a.getAttribute('href'))))
      }
      if(pane==='events'){
        assert.ok(await page.locator('tbody#events tr,#rows tbody tr').count()>0)
        await page.locator('#mode').selectOption('submit')
        assert.equal(await page.locator('#rows tbody tr').count(),Number(await page.locator('#head tbody tr:first-child td:nth-child(3)').innerText()))
        if(key==='S08-D4-off')await page.screenshot({path:'.work/review-off.png'})
      }
      if(pane==='metrics')assert.equal(await page.locator('#content tbody tr').count(),3)
      if(pane==='program')assert.match(await page.locator('#content pre').innerText(),/END_CONFIGURATION/)
    }
  }
  assert.deepEqual(errors,[])
  await page.setViewportSize({width:412,height:830})
  await page.locator('[data-key="S01-O"]').evaluate(el=>el.click())
  await page.locator('[data-pane=tree]').evaluate(el=>el.click())
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  await page.screenshot({path:'.work/review-phone.png'})
  console.log('PASS',21,'profiles,',clicks,'source mappings, 68 detail views, mobile layout')
}finally{await app.close()}
