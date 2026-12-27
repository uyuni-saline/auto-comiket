const {buildTitle,buildTitleParts,sanitizeFilename,inferImageExtension} = require('../melon-archive.user.js')
const raw = require('node:fs').readFileSync(0,'utf8')
const output = JSON.parse(raw).map(product=>{
 const composed=buildTitle(product)
 return {parts:buildTitleParts(product),stem:sanitizeFilename(composed),ext:inferImageExtension(product.mime,product.cover)}
})
process.stdout.write(JSON.stringify(output))
