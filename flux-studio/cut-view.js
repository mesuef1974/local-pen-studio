// What the cut page says about a built piece. Pure, so it is testable without a browser.
const GRIP_MM=2.5; // a joint between the name and the ring narrower than this is easy to snap
const NECK_MM=1.5; // the thinnest neck worth cutting; not yet checked on a cut piece
const MAX_MM=280; // the largest size the page accepts (cut.html, SIZE_MM in cut_design.py)

export function describe(piece){
 const warnings=[],longest=Math.max(piece.widthMm,piece.heightMm);
 if(piece.pieces!==1)warnings.push(`القطعة ليست واحدة (${piece.pieces} أجزاء)؛ لا تقصّها.`);
 if(piece.weakParts>0)warnings.push(`أجزاء ضعيفة التثبيت: ${piece.weakParts}. غيّر الخط أو اختصر الاسم؛ تكبير المقاس لا يغيّرها.`);
 // Every length of the piece grows with its size, so the thinnest neck says how small it may be cut.
 if(piece.neckMm<NECK_MM){
  const safe=Math.ceil(longest*NECK_MM/piece.neckMm);
  warnings.push(safe<=MAX_MM?`أرفع وصلة في القطعة ${piece.neckMm} مم بهذا المقاس؛ كبّره إلى ${safe} مم على الأقل.`
   :`أرفع وصلة في القطعة ${piece.neckMm} مم، ولا يكفيها أكبر مقاس؛ غيّر الخط أو اختصر الاسم.`);
 }
 const grips=piece.grips||[];
 if(grips.length&&grips.length<=2&&Math.min(...grips)<GRIP_MM)
  warnings.push(`الاسم مثبَّت بالإطار في موضعين فقط، أضيقهما ${Math.min(...grips)} مم؛ تعامل مع القطعة بحذر أو جرّب خطًّا آخر.`);
 const neck=piece.neckMm?` · أرفع وصلة ${piece.neckMm} مم`:'';
 return {facts:`المقاس ${piece.widthMm}×${piece.heightMm} مم · الفتحات ${piece.holes}${neck}`,warnings};
}

// A file name that keeps the Arabic name and drops what Windows refuses.
export function fileName(name,mirrored){
 const safe=name.trim().replace(/[\\/:*?"<>|.]+/g,'').replace(/\s+/g,'-')||'cut';
 return `${safe}${mirrored?'-mirrored':''}.svg`;
}
