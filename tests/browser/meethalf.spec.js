import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {mkdir} from 'node:fs/promises';

const capture = process.env.MEETHALF_CAPTURE_SCREENSHOTS === '1';

test('landing, accessible layout and interactive recommendations', async ({page}) => {
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  const sizes=[[360,800],[390,844],[768,1024],[1024,768],[1440,900],[1920,1080]];
  if(capture) await mkdir('docs/screenshots',{recursive:true});
  for(const [width,height] of sizes){
    await page.setViewportSize({width,height});
    await page.goto('/');
    await expect(page.getByRole('heading',{name:'Different places. One perfect meeting.'})).toBeVisible();
    await expect(page.getByRole('button',{name:'Create room'})).toBeVisible();
    await expect(page.getByRole('link',{name:'Demo',exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    if(capture && (width===390 || width===1440)){
      await page.waitForTimeout(1750);
      await page.screenshot({path:`docs/screenshots/landing-${width}.png`,fullPage:true});
    }
  }
  await page.getByRole('link',{name:'Demo',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Recommended venues'})).toBeVisible();
  await page.getByLabel('Diya transportation').selectOption('drive');
  await expect(page.getByLabel('Diya transportation')).toHaveValue('drive');
  await page.getByRole('button',{name:'Simulate a group vote'}).click();
  await expect(page.getByRole('heading',{name:'Meeting Passport'})).toBeVisible();
  await page.getByLabel('Scenario').selectOption('bengaluru');
  await expect(page.getByLabel('Riya transportation')).toBeVisible();
  await page.getByRole('link',{name:'Algorithm Lab'}).last().click();
  await expect(page.getByText('Weighted centroid',{exact:true})).toBeVisible();
  const violations=(await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21aa']).analyze()).violations;
  expect(violations.map(v=>v.id)).toEqual([]);
  expect(errors).toEqual([]);
});

test('two browsers create, join, synchronize, vote, finalize and export', async ({browser, baseURL}) => {
  const hostContext=await browser.newContext({baseURL,permissions:['geolocation'],geolocation:{latitude:26.9124,longitude:75.7873,accuracy:20}});
  const guestContext=await browser.newContext({baseURL,acceptDownloads:true});
  const host=await hostContext.newPage(), guest=await guestContext.newPage();
  await host.goto('/');
  await host.getByLabel('Meeting name').fill('Saturday Coffee');
  await host.getByLabel('Your display name').fill('Host Tara');
  await host.getByRole('button',{name:'Create room'}).click();
  await expect(host.getByRole('heading',{name:'Saturday Coffee'})).toBeVisible();
  await expect(host.locator('#connection')).toHaveText('Live · WebSocket');
  const session=(await hostContext.cookies()).find(cookie=>cookie.name==='meethalf_session');
  expect(session?.httpOnly).toBe(true);
  if (baseURL.startsWith('https:')) expect(session.secure).toBe(true);
  await host.getByRole('button',{name:'Invitation QR'}).click();
  await expect(host.getByRole('img',{name:'Meeting invitation QR code'})).toBeVisible();
  if (process.env.MEETHALF_TEST_MAP_NETWORK) {
    const style = host.waitForResponse(response => response.url().includes('tiles.openfreemap.org/styles/'));
    await host.getByRole('button',{name:'Show street map'}).click();
    expect((await style).ok()).toBe(true);
    await expect(host.locator('.maplibregl-canvas')).toBeVisible();
    await expect(host.getByText('Street map ready.',{exact:true})).toBeVisible();
    if(capture){
      await mkdir('docs/screenshots',{recursive:true});
      await host.locator('#street-map').screenshot({path:'docs/screenshots/street-map.png'});
    }
    await host.getByRole('button',{name:'Place my origin'}).click();
    await host.locator('.maplibregl-canvas').click({position:{x:240,y:230}});
    await expect(host.locator('#start-form').getByLabel('Latitude',{exact:true})).not.toHaveValue('');
    await host.getByRole('button',{name:'Show atlas summary'}).click();
  }
  const roomURL=host.url();
  await guest.goto(roomURL);
  await expect(guest.getByRole('heading',{name:'Meeting unavailable'})).toBeVisible();
  const invitation=await host.locator('.invite a').getAttribute('href');
  await guest.goto('/');
  await guest.getByText('Join with an invitation',{exact:true}).click();
  await guest.getByLabel('Meeting invitation').fill(invitation);
  await guest.getByRole('button',{name:'Open invitation'}).click();
  await guest.getByLabel('Your display name').fill('Guest Dev');
  await guest.getByRole('button',{name:'Join meeting'}).click();
  await expect(guest.getByRole('heading',{name:'Saturday Coffee'})).toBeVisible();
  await expect(host.locator('#room-people').getByText('Guest Dev',{exact:true})).toBeVisible();
  const future=new Date(Date.now()+7200000);
  future.setMinutes(future.getMinutes()-future.getTimezoneOffset());
  const start=future.toISOString().slice(0,16);
  const end=new Date(future.getTime()+3600000).toISOString().slice(0,16);
  for(const participant of [host,guest]){
    await participant.getByText('Find a time that works',{exact:true}).click();
    await participant.getByLabel('Available from',{exact:true}).fill(start);
    await participant.getByLabel('Available until',{exact:true}).fill(end);
    await participant.getByRole('button',{name:'Save availability',exact:true}).click();
    await expect(participant.getByText('Availability saved.',{exact:true})).toBeVisible();
  }
  await expect(host.getByText(/Overlap from/)).toBeVisible();
  await host.getByRole('button',{name:'Use my location'}).click();
  await expect(host.locator('#start-form').getByLabel('Latitude',{exact:true})).toHaveValue('26.912400');
  await host.getByRole('checkbox').check();
  await host.getByRole('button',{name:'Save origin and mark ready'}).click();
  await expect(host.getByText('Your private origin is saved.')).toBeVisible();
  await guest.getByLabel('Latitude',{exact:true}).fill('26.9');
  await guest.getByLabel('Longitude',{exact:true}).fill('75.8');
  await guest.getByLabel('Transport',{exact:true}).selectOption('cycle');
  await guest.getByRole('checkbox').check();
  await guest.getByRole('button',{name:'Save origin and mark ready'}).click();
  await expect(host.locator('#room-people').getByText('Ready',{exact:true})).toHaveCount(2);
  await host.getByText('Add a venue by coordinates').click();
  const venue=host.locator('#venue-form');
  await venue.getByLabel('Venue name').fill('Corner Café');
  await venue.getByLabel('Latitude').fill('26.915');
  await venue.getByLabel('Longitude').fill('75.79');
  await venue.getByRole('button',{name:'Add venue'}).click();
  await expect(host.getByText('Corner Café',{exact:true})).toBeVisible();
  await host.getByRole('button',{name:'Compare venues'}).click();
  await expect(guest.getByRole('heading',{name:'Recommended venues'})).toBeVisible();
  await guest.getByRole('button',{name:'Vote for this venue'}).click();
  await expect(host.getByText('Top match · Custom point · Pareto · 1 vote(s)')).toBeVisible();
  await host.getByRole('button',{name:'Use the shared time',exact:true}).click();
  await expect(host.getByLabel('Meeting time',{exact:true})).toHaveValue(start);
  await host.getByRole('button',{name:'Finalize meeting'}).click();
  await expect(guest.getByRole('heading',{name:'Meeting Passport'})).toBeVisible();
  await guest.getByRole('button',{name:'Itinerary QR'}).click();
  await expect(guest.getByRole('img',{name:'Meeting itinerary QR code'})).toBeVisible();
  const download=guest.waitForEvent('download');
  await guest.getByRole('link',{name:'Download calendar'}).click();
  expect((await download).suggestedFilename()).toBe('meethalf.ics');
  await host.reload();
  await expect(host.getByRole('heading',{name:'Meeting Passport'})).toBeVisible();
  if(capture){
    await mkdir('docs/screenshots',{recursive:true});
    await host.screenshot({path:'docs/screenshots/finalized-room.png',fullPage:true});
  }
  await guest.getByRole('link',{name:'My meetings'}).first().click();
  await guest.getByRole('button',{name:'Sign out'}).click();
  await expect(guest).toHaveURL(new URL('/',baseURL).href);
  await guest.goto(roomURL);
  await expect(guest.getByRole('heading',{name:'Meeting unavailable'})).toBeVisible();
  await hostContext.close();
  await guestContext.close();
});
