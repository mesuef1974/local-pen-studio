import test from 'node:test';
import assert from 'node:assert/strict';
import {describe,fileName} from './cut-view.js';

const piece={widthMm:102.9,heightMm:120,holes:47,pieces:1,weakParts:0,neckMm:1.55};

test('a sound piece has no warnings',()=>{
 assert.deepEqual(describe(piece).warnings,[]);
 assert.match(describe(piece).facts,/102\.9×120/);
 assert.match(describe(piece).facts,/أرفع وصلة 1\.55 مم/);
});

test('loose, weak and thin pieces are each reported',()=>{
 assert.equal(describe({...piece,pieces:2,weakParts:1,neckMm:1.0}).warnings.length,3);
 assert.match(describe({...piece,weakParts:1}).warnings[0],/تكبير المقاس لا يغيّرها/);
});

test('a thin neck asks for the size that makes it thick enough, or for another name when none does',()=>{
 assert.match(describe({...piece,widthMm:68.6,heightMm:80,neckMm:1.04}).warnings[0],/كبّره إلى 116 مم/);
 assert.match(describe({...piece,neckMm:0.6}).warnings[0],/لا يكفيها أكبر مقاس/);
 assert.deepEqual(describe({...piece,widthMm:68.6,heightMm:80,neckMm:2.0}).warnings,[]);
});

test('a name held by two joints warns only when one of them is narrow',()=>{
 const held=grips=>describe({...piece,grips}).warnings;
 assert.equal(held([12.1,2.0]).length,1);
 assert.match(held([12.1,2.0])[0],/2 مم/);
 assert.deepEqual(held([12.1,4.0]),[]);
 assert.deepEqual(held([2.0,2.2,9.0]),[]);
 assert.deepEqual(held([]),[]);
});

test('file names keep Arabic and drop reserved characters',()=>{
 assert.equal(fileName(' مسك ',true),'مسك-mirrored.svg');
 assert.equal(fileName('a/b:c d',false),'abc-d.svg');
 assert.equal(fileName('..',false),'cut.svg');
});
