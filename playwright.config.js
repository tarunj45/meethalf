import {defineConfig} from '@playwright/test';
const externalBase = process.env.MEETHALF_TEST_BASE_URL;
export default defineConfig({
  testDir:'./tests/browser',
  fullyParallel:false,
  workers:1,
  reporter:'list',
  timeout:externalBase ? 120000 : 30000,
  expect:{timeout:externalBase ? 18000 : 5000},
  use:{
    baseURL:externalBase || 'http://127.0.0.1:8767',
    channel:process.env.MEETHALF_BROWSER_CHANNEL || undefined,
    launchOptions:process.env.MEETHALF_TEST_MAP_NETWORK ? {args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']} : {},
    screenshot:'only-on-failure',
    trace:'retain-on-failure',
  },
  webServer:externalBase ? undefined : {
    command:'python -m uvicorn meethalf.app:app --host 127.0.0.1 --port 8767 --no-access-log',
    url:'http://127.0.0.1:8767/ready',
    env:{DATABASE_URL: 'test-browser.sqlite3', PUBLIC_ORIGIN:''},
    timeout:20000,
    reuseExistingServer:false,
  }
});
