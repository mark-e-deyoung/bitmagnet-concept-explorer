import {nvdaTest as test} from '@guidepup/playwright';
import {nativeJourney} from './native-journey.mjs';
test('Native NVDA / Chromium speech and search/concept actions',async({page,nvda},info)=>nativeJourney(page,nvda,info));
