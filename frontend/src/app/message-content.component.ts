import { Component, Input, OnChanges } from '@angular/core';

interface Span { text:string; kind:'text'|'bold'|'code'; }
interface Block { kind:'heading'|'paragraph'|'list'|'code'|'table'; level?:number; text?:string; spans?:Span[]; rows?:string[][]; items?:Span[][]; }

// Text-only Markdown subset. Source/model HTML is never executed or passed to innerHTML.
@Component({
  selector:'app-message-content', standalone:true,
  template:`@for(block of blocks; track $index) {
    @if(block.kind === 'code') {<pre><code>{{block.text}}</code></pre>}
    @else if(block.kind === 'table') {<div class="table-wrap"><table>@for(row of block.rows; track $index; let first=$first) {<tr>@for(cell of row; track $index) {@if(first){<th>{{cell}}</th>}@else{<td>{{cell}}</td>}}</tr>}</table></div>}
    @else if(block.kind === 'list') {<ul>@for(item of block.items; track $index) {<li>@for(span of item; track $index) {<span [class.bold]="span.kind === 'bold'" [class.inline-code]="span.kind === 'code'">{{span.text}}</span>}</li>}</ul>}
    @else if(block.kind === 'heading') {<h3>@for(span of block.spans; track $index) {<span>{{span.text}}</span>}</h3>}
    @else {<p>@for(span of block.spans; track $index) {<span [class.bold]="span.kind === 'bold'" [class.inline-code]="span.kind === 'code'">{{span.text}}</span>}</p>}
  }`,
  styles:[`:host{display:block;overflow-wrap:anywhere}p{white-space:pre-wrap;line-height:1.65;margin:10px 0}h3{font-size:1.08rem;color:#145a98;margin:14px 0 8px}ul{padding-left:24px;line-height:1.65}.bold{font-weight:650}.inline-code,pre{font-family:Consolas,monospace;background:#edf2f7}.inline-code{padding:2px 4px;border-radius:4px}pre{white-space:pre-wrap;overflow:auto;padding:14px;border-radius:8px}.table-wrap{overflow:auto}table{border-collapse:collapse;font-size:.9rem;width:100%}th,td{border:1px solid #dce5ee;padding:8px;text-align:left}th{background:#edf5fc}`]
})
export class MessageContentComponent implements OnChanges {
  @Input() text = '';
  blocks:Block[]=[];
  spans(text:string):Span[] {return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean).map(part=>({text:part.startsWith('**')?part.slice(2,-2):part.startsWith('`')?part.slice(1,-1):part,kind:part.startsWith('**')?'bold':part.startsWith('`')?'code':'text'}));}
  ngOnChanges():void {
    const lines=this.text.replace(/\r/g,'').split('\n');this.blocks=[];
    const cells=(line:string)=>line.trim().replace(/^\||\|$/g,'').split('|').map(c=>c.trim());
    for(let i=0;i<lines.length;i++) {
      const line=lines[i];if(!line.trim())continue;
      if(line.trim().startsWith('```')) {const content:string[]=[];while(++i<lines.length && !lines[i].trim().startsWith('```'))content.push(lines[i]);this.blocks.push({kind:'code',text:content.join('\n')});continue;}
      if(line.includes('|') && i+1<lines.length && /^\s*\|?\s*:?-{3,}/.test(lines[i+1])) {const rows=[cells(line)];i++;while(i+1<lines.length && lines[i+1].includes('|'))rows.push(cells(lines[++i]));this.blocks.push({kind:'table',rows});continue;}
      const heading=/^(#{1,6})\s+(.+)$/.exec(line);if(heading){this.blocks.push({kind:'heading',level:heading[1].length,spans:this.spans(heading[2])});continue;}
      if(/^\s*(?:[-*]|\d+[.)])\s+/.test(line)) {const items:Span[][]=[];do{items.push(this.spans(lines[i].replace(/^\s*(?:[-*]|\d+[.)])\s+/,'')));if(i+1>=lines.length || !/^\s*(?:[-*]|\d+[.)])\s+/.test(lines[i+1]))break;i++;}while(true);this.blocks.push({kind:'list',items});continue;}
      this.blocks.push({kind:'paragraph',spans:this.spans(line)});
    }
  }
}
