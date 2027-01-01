// Terrain and reusable SVG sprites. Addresses come from the city snapshot.
const colors={farmer:"#e9ac32",teacher:"#9769c3",engineer:"#417dab",forester:"#3c945c",square:"#4eb29c",builder:"#de6a40",fisher:"#2a9fa9"};
const T=(x,y,s,scale=1)=>`<g transform="translate(${x} ${y}) scale(${scale})">${s}</g>`;
const P=(d,c,more="")=>`<path d="${d}" fill="${c}" ${more}/>`;
const E=(x,y,w,h,c)=>`<ellipse cx="${x}" cy="${y}" rx="${w}" ry="${h}" fill="${c}"/>`;
const L=(d,c,w=2)=>P(d,"none",`stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"`);
const R=(x,y,w,h,c,r=0,more="")=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${c}" ${more}/>`;
const many=(n,fn)=>Array.from({length:n},(_,i)=>fn(i)).join("");
let seed=23, islandScenery=[], roadPlanner=null;
const ROAD_RING_IDS = ["farmer", "teacher", "engineer", "builder", "fisher", "forester"];
function rand(){seed=seed*16807%2147483647;return seed/2147483647}
function pine(x,y,k=1){
 const phase=(seed%997)/997;
  const sway=Math.abs(Math.round(x*13+y*7+k*5))%5===0?"tree-sway":"tree-still";
 const g=rand()>.5?["#146f6b","#21937d","#35b48a","#7bdba2"]:["#166a82","#218891","#32b49f","#7ad8c1"];
 const style=`--sway-delay:${(-phase*6).toFixed(2)}s;--sway-duration:${(4.2+phase*2.4).toFixed(2)}s;--sway-angle:${(1.9+phase*.8).toFixed(2)}deg`;
 const crown=many(4,i=>{
  const w=(22-i*3.3).toFixed(1),l=(w*.56).toFixed(1),h=(w*.28).toFixed(1);
  return T(0,-i*11,P(`M0 -34Q${h} -25 ${w} -4Q${l} 8 0 13Q-${l} 8 -${w} -4Q-${h} -25 0 -34Z`,g[i])+
   P(`M0 -34Q-${h} -25 -${w} -4Q-${l} 8 0 13Q-${l*.36} 0 -${h*.48} -16Q-${h*.4} -28 0 -34Z`,"#ffffff22"));
 });
 return T(x,y,E(3,2,20,6,"#1d484044")+R(-3,-22,6,24,"#7c5135",2.5)+R(-2.5,-21,1.8,20,"#b1764d",1)+
  `<g class="${sway}" style="${style}">${crown}</g>`,k)
}
function bush(x,y,k=1){
 const phase=(seed%991)/991;
  const sway=Math.abs(Math.round(x*11+y*5+k*3))%5===0?"tree-sway":"tree-still";
 const g=phase>.5?["#298c62","#3aa768","#61c975","#a0e17a"]:["#2b8774","#3ea07c","#67c787","#a5e690"];
 const style=`--sway-delay:${(-phase*7).toFixed(2)}s;--sway-duration:${(3.9+phase*1.8).toFixed(2)}s;--sway-angle:${(1.25+phase*.55).toFixed(2)}deg`;
 return T(x,y,E(3,2,19,6,"#1d484044")+R(-2,-20,5,22,"#8a5937")+
  `<g class="${sway} bush-sway" style="${style}">`+E(-7,-24,15,14,g[0])+E(6,-25,14,13,g[1])+E(0,-32,13,13,g[2])+E(-7,-35,8,7,g[3])+E(10,-25,5,7,g[2])+`</g>`,k)
}
const wood="#965938",cream="#fff0bd",ink="#284751";
function windowBox(x,y){
 return T(x,y,R(-2,-2,16,19,cream)+R(0,0,12,15,"#386680")+P("M0 0H12L0 14","#76baca")+L("M6 0V15M0 7H12","#f9f0c3",1.5)+R(-3,15,18,3,wood))
}
const roof={red:["#f57549","#ba4534","#ffb65c"],blue:["#42849a","#305c71","#69b9c3"],green:["#45a589","#247867","#82ce97"]};
function house(x,y,k=1,t="red",wall="#ffe8b1",floors=1){
 const [a,b,c]=roof[t], h=floors*27+13;
 return T(x,y,P("M-72-1L-10-29 89 0 11 37Z","#30634742")+
 P(`M-62 -${h}v${h}l68 28v-${h}l-34 -43Z`,wall)+P(`M6 28L65 3v-${h}L6 ${28-h}Z`,"#d1a26d")+
 L("M-62 -4L6 24 65 -1","#9e744f",7)+
 `<g transform="translate(-60 0) skewY(22)">`+R(24,-28,17,28,wood)+R(27,-25,11,24,"#754a36")+E(35,-12,1.4,1.4,"#ffe096")+windowBox(5,-24)+windowBox(47,-24)+
 (floors===2?windowBox(6,-52)+windowBox(26,-52)+windowBox(47,-52)+R(0,-33,65,4,wood):"")+`</g><g transform="translate(6 28) skewY(-23)">`+many(floors,i=>windowBox(10,-25-i*27)+windowBox(35,-25-i*27))+R(53,-h,5,h,wood)+"</g>"+
 T(0,-h,P("M-68 5L-30-31 31-57 71 1 4 31-30-21Z",b)+P("M-30-31L32-58 72-1 6 26Z",a)+L("M-30-31L32-58","#ffe1a0",5)+many(4,i=>L(`M${-21+i*7} ${-20+i*11}l62-26`,b+"66",2.5))+
 L("M-67 4L-30-31 6 26",c,6)+L("M6 26L71 -1",b,5)+E(-29,0,7,7,wood)+E(-29,0,4,4,"#8ac3cb")),k)
}
function wind(x,y,k){
 return T(x,y,E(2,2,28,8,"#326c5355")+P("M-15 0L-8-72H8L15 0Q0 8-15 0",cream)+P("M3 -72H8L15 0Q9 5 1 4","#cc9c6d")+P("M-14 -64L0-85 14 -64Z","#cd5242")+R(-9,-14,8,16,wood)+
 T(0,-65,'<g class="rotor">'+many(4,i=>`<g transform="rotate(${i*90})">`+P("M4 -2L45 -8 48 3 6 2Z","#fff8e4")+L("M1 0L49 3",wood,2)+"</g>")+E(0,0,6,6,wood)+"</g>"),k)
}
function wheat(x,y){
 return T(x,y,`<g transform="matrix(1 .4 -1 .4 0 0)">`+R(0,0,95,58,"#bb793b",4)+many(6,i=>R(1,2+9*i,92,6,"#ffca4c",3)+R(1,1+9*i,92,3,"#ffe97c",2))+"</g>"+many(6,i=>R(-59+i*18,10+i*7,4,18,wood))+L("M-57 15l90 36","#fff3ce",4))
}
function boat(x,y,k){
  return T(x,y,`<g class="boat-bob" style="--boat-delay:${(-Math.abs(x)%7).toFixed(2)}s">`+E(0,5,44,10,"#278ea133")+P("M-38 -6L37 -9 24 7-21 7Z","#985342")+L("M-38 -6L37 -9","#fff0bf",5)+L("M0 -6V-65",wood,3)+P("M-4-62L-34-13H-4Z","#fff8df")+P("M4-57L29-17H4Z","#f2784f")+P("M1-65L18-60 1-56Z","#d54e33")+L("M-28 11h34m9 -1h14","#daffff",2)+"</g>",k)
}
function flag(x,y){return T(x,y,L("M0 0V-30",wood,3)+P("M0-30L23-27 16-21 24-16 0-19Z","#f06144"))}
function tower(x,y){return T(x,y,P("M-19 0V-43L0-36V8Z",cream)+P("M0 8V-36L18-43V0Z","#e8bb82")+P("M-24-40L-2-75 24-40 0-30Z","#387791")+P("M-2-75L24-40 0-30Z","#284d63")+E(-8,-22,8,9,"#a45a36")+E(-8,-22,6,7,"#fff9da")+L("M-8-26v4l3 2",ink,1.6)+flag(-2,-74))}
function siteArt(id){
 switch(id){
 case "teacher":return house(-57,0,.68,"red")+house(52,0,.72,"red")+house(0,26,.95,"red","#fff4cd",2)+tower(-12,-54);
 case "engineer":return wind(35,-8,1.22)+wind(-54,8,.95)+house(6,33,.6,"blue");
 case "farmer":return wheat(-49,-14)+house(8,0,.81,"red","#efb96d")+wheat(25,1)+T(64,20, R(-12,-45,24,44,"#e8c89c")+E(0,-44,12,6,"#af553a")+P("M-12 -44L0-56 12 -44","#ee7d46")+E(0,0,12,4,"#d3a379"));
 case "forester":return house(0,4,.9,"green","#efbe7c")+many(5,i=>T(5+i%3*13,22+i%3*5-Math.floor(i/3)*15,L("M0 0l38-16",wood,13)+E(0,0,6,7,"#ffcb7a")+E(0,0,3,4,"#c27745")));
 case "builder":return T(58,8,L("M0 0V-112M-44-105H29","#b1672e",9)+L("M-44 -105L0-120 27-105M-44-102v25",ink,2)+L("M-3 -5V-114M-44-108H27","#ffbf40",6)+R(-54,-78,18,15,"#b67332"))+house(-16,18,.8,"red")+R(34,16,24,17,"#cb8541")+L("M36 17l18 13M54 17L36 30","#f9c270",3);
 case "square":return E(0,12,92,38,"#e7cb8d")+E(0,10,87,35,"#ffe4b2")+house(0,-1,.91,"blue","#fff6d8",2)+flag(0,-104)+T(-20,46,E(0,1,29,12,"#c28764")+E(0,-3,30,12,"#fff7dd")+E(0,-3,25,9,"#45bada")+R(-3,-25,6,23,cream)+E(0,-22,12,5,"#fef4d4")+E(0,-23,10,4,"#46c9df")+L("M0-24Q-2-41-8-33M0-24Q2-41 8-33","#e2ffff"));
 case "fisher":return T(-20,25,many(14,i=>P(`M${-i*5} ${i*3}l41 16 -4 3 -41 -16Z`,"#ad6a3e")+L(`M${-i*5} ${i*3}l41 16`,"#edb665",2)))+house(0,9,.8,"blue")+boat(41,58,.65);
 }}
function island(){
 seed=88;
 islandScenery=[];
 const land="M130 326Q109 285 165 258L331 177Q395 146 463 149L539 145Q597 137 632 165L715 211Q769 205 797 242L881 302Q918 320 887 370L866 412Q909 451 862 478L767 535Q758 566 679 562L571 607Q540 646 482 602L402 595Q337 610 322 559L215 521Q113 497 152 431Q83 419 127 371Z";
 let out=`<defs>
  <linearGradient id="meadowWarm" x1="0" y1="0" x2=".9" y2="1"><stop offset="0" stop-color="#c9ed82"/><stop offset=".52" stop-color="#abd969"/><stop offset="1" stop-color="#86c163"/></linearGradient>
  <linearGradient id="sandWarm" x1="0" y1="0" x2=".8" y2="1"><stop offset="0" stop-color="#fff0b5"/><stop offset=".55" stop-color="#f6d58c"/><stop offset="1" stop-color="#e4ac68"/></linearGradient>
  <radialGradient id="lagoonLight" cx="50%" cy="46%" r="58%"><stop offset="0" stop-color="#d7fff3" stop-opacity=".5"/><stop offset=".68" stop-color="#a4f2e2" stop-opacity=".18"/><stop offset="1" stop-color="#7bdce1" stop-opacity="0"/></radialGradient>
  <clipPath id="inland">${P(land,"#fff")}</clipPath>
 </defs>`;
  out+=`<g class="sea-glints">`+many(180,()=>T(rand()*1900-450,rand()*1450-330,L("M0 0q5 3 10 0t9 0",rand()>.65?"#dcffff99":"#349cbb47",2),.4+rand()*1.25))+"</g>";
 out+=T(-25,22,P(land,"#37b6c23b",'stroke="#d8fffb33" stroke-width="85"'))+
  T(0,25,P(land,"url(#lagoonLight)",'stroke="url(#lagoonLight)" stroke-width="46"'))+
  T(0,25,P(land,"#63cdd0",'stroke="#b4f7ed" stroke-width="33"'))+
  T(0,21,P(land,"#e8b56d",'stroke="url(#sandWarm)" stroke-width="19"'))+
  T(0,10,P(land,"#93a950",'stroke="#ffdf92" stroke-width="14"'))+
  P(land,"url(#meadowWarm)")+
  T(0,9,P(land,"none",'stroke="#f4ffe0" stroke-opacity=".34" stroke-width="2.4"'));
 out+=`<g clip-path="url(#inland)">`+
  many(260,()=>E(rand()*820+90,rand()*480+140,rand()*5+1,rand()*2+1,rand()>.5?"#c9ec80":"#82bc5d"))+
  `<g class="meadow-grass">`+many(90,()=>T(110+rand()*780,150+rand()*450,L("M-3 1l-2-5M0 1v-6m3 6l2-4","#6faa50",1.5)))+`</g>`;
 out+='</g>';
 out+=boat(108,556,.78)+boat(897,218,.65)+boat(724,625,1.02);
 for(const [x,y,n] of [[169,325,8],[362,236,8],[618,217,8],[838,340,9],[767,415,6],[588,334,4],[349,395,5],[184,432,5],[305,516,4],[576,548,4],[626,439,3],[405,285,3],[377,490,3],[305,336,3],[431,193,2],[538,194,3]]){
  for(let i=0;i<n;i++){
   const paint=rand()>.3?pine:bush;
   const tx=x+rand()*65-32, ty=y+i*7-20, tk=.45+rand()*.45;
   // Trees live in the depth-sorted world layer, not in the flat backdrop.
   // The trunks meet the ground at y=+2 inside their scaled sprite.
   islandScenery.push(`<g class="world-item world-tree" data-world-y="${(ty+2.2*tk).toFixed(1)}">${paint(tx,ty,tk)}</g>`);
  }
 }
 const petals=["#fff9e3","#ffe4a3","#ffc7cf","#d9ecff"];
 let flowers="";
  for(let i=0;i<32;i++){
  const fx=118+rand()*768,fy=155+rand()*435,s=.55+rand()*.65,col=petals[i%petals.length];
  flowers+=T(fx,fy,E(0,0,3.4*s,1.45*s,col)+E(0,-2.4*s,1.45*s,1.45*s,col)+E(-2.5*s,0,1.45*s,1.45*s,col)+E(2.5*s,0,1.45*s,1.45*s,col)+E(0,0,.95*s,.95*s,"#f4ad37"));
 }
 out+=`<g clip-path="url(#inland)" class="meadow-flowers">${flowers}</g>`;
 return `<g class="island-scene">${out}</g>`;
}
function oreCart(x, y) {
  return T(x, y, E(0, 2, 17, 4, "#785f5944") +
    P("M-13-10L-9-21-2-17 3-23 11-19 14-9Z", "#748897") +
    P("M0-11L4-23 8-19 7-12ZM-11-14L-6-21-4-13Z","#bef4e8") +
    P("M-16-15H16L12-3H-11Z", "#b45e36") + R(-16,-15,32,4,"#ffad48",1) +
    many(2,i=>T(i*15-7,-2,E(0,0,4,4,ink)+E(0,0,1.6,1.6,cream))));
}

function chimney(x, y, color) {
  return T(x, y, P("M-7 0L-5-33H5L7 0Z", color) + R(-5,-26,10,5,cream) +
    R(-7,-35,14,5,ink,1) + E(0,-35,7,2,cream) + E(0,-35,5,1.4,ink));
}

function breadSign(x, y) {
  return T(x, y, R(-21,-11,42,22,"#97482e",9) + R(-19,-10,38,18,"#fff3c5",8) +
    R(-15,-7,30,12,"#e08c30",6) + many(3,i=>L(`M${i*7-9}-6l3 5`,"#ffe89b",2.4)));
}

function tent(color, shade) {
  return P("M-42-1L-18-40 10-52 36-11 6 16Z",color) +
    P("M-18-40L10-52 36-11 6 16Z",shade) + P("M-33 2L-18-33-7 10Z",ink) +
    L("M-42-1L-18-40 10-52M-18-40L6 16",cream,3) +
    L("M-40-2L-48 4M6 13L15 21M-2-45L22-5",wood,2);
}

// All templates draw around the plot centre, normalized to 100 map units.
// Unknown kinds still get a clickable building, never custom SVG from state.
function buildingArt(template, level = 1) {
  const municipal = siteArt(template);
  if (municipal) return T(0, 0, municipal, template === "fisher" ? .69 : .49);
  const slab = P("M-49 1L0-21 49 1 0 24Z", "#3c764950") +
    P("M-47-3L0-24 47-3 0 18Z", "#ffe4ae");
  switch (template) {
    case "prospecting":
      return slab + tent("#ffe59b","#ee9032") + oreCart(20,8) +
        L("M-38 4L-27-26",wood,4) + L("M-39-27Q-27-30-18-19",ink,4);
    case "mine":
      return slab + P("M-47-5L-42-27-31-33-25-49-5-57 8-47 17-54 35-37 44-5 4 14Z","#8595a0") +
        P("M-47-5L-31-33-24-26-7-55 0-35 16-39 6 1Z","#b9c6c3") +
        P("M8-47L17-54 21-29 35-37 44-5 4 14Z","#586e7b") +
        P("M-28 2V-14A18 18 0 0 1 8-14V12Z",ink) +
        L("M-30 2V-33L11-26V9M-30-19L-19-31M-1-27L11-15",wood,6) +
        L("M-35-35L15-27M-32-33V1M10-26V9","#ffbf63",3) +
        L("M-14-3L-34 7M-3 0L-20 12","#71828a",3) +
        R(-14,-27,8,8,"#ffda60",2) + E(-10,-23,2,3,"#fffbe1") +
        T(-6,-54,flag(0,0),.72) + oreCart(22,8) + bush(-36,4,.23);
    case "oven":
      return slab + chimney(15,-21,"#bd6044") + E(0,-5,33,26,"#b45d3c") +
        P("M-34 0Q-26-54 21-24L7 5Z","#ee9551") + R(-23,-15,27,22,ink,8) +
        P("M-20 3L-14-9-10-2-4-11 0 3Z","#ffbe38") + breadSign(-6,-31);
    case "bakery":
      return slab + house(-3,-1,.57,"red","#ffe59a") + chimney(19,-29,"#b55b40") +
        many(6,i=>T(-38+i*7,-17+i*2.8,P("M0 0L6-9 13-6 7 3V7Q3 9 0 4Z",i%2 ? "#ffedc8" : "#d94d44"))) +
        breadSign(-14,-33) + bush(29,2,.35);
    case "industrial":
    case "craft":
      return slab + tent(template === "craft" ? "#84d5b0" : "#b0d8e5",
        template === "craft" ? "#288a77" : "#427a91") +
        R(6,-9,29,17,wood,2) + R(3,-13,36,7,"#ffbf64",2) +
        L("M10-20L28-37","#98472b",5) + L("M21-41L33-30",ink,8);
    case "fieldstudio":
      return slab + tent("#ffcdac","#d96459") +
        L("M22-21L13 6M22-21L29 6M22-21L22 9",ink,3) +
        R(9,-33,25,17,ink,3) + P("M8-29L-3-34V-15L8-20Z",ink) +
        E(28,-28,3,3,"#ff764d") + E(17,-25,5,5,cream);
    case "silicon":
    case "foundry":
    case "forge": {
      const cool = template === "silicon";
      const forge = template === "forge";
      return slab + chimney(22,-29,cool ? "#3b8ca2" : "#bf6549") +
        (forge ? "" : chimney(6,-25,cool ? "#6dbdc5" : "#e8884c")) +
        P("M-35 0V-33L-11-22V-35L10-23 34-34V-3L4 12Z",cool ? "#77b9cf" : "#d78151") +
        P("M4-19L34-34V-3L4 12Z",cool ? "#427794" : "#844436") +
        L("M-35-33L-11-22V-35L5-25 34-34",cream,3) +
        many(3,i=>T(9+i*8,-17-i*4,R(0,0,5,10,"#ffdf99",1))) +
        R(-28,-17,22,20,ink,5) + (cool ? P("M-24-8L-17-15-10-8-17 0Z","#b2f3fc") :
          P("M-25 1L-24-9-20-5-17-14-9 1Z","#ffbb3b")) +
        (forge ? T(18,9,R(-8,-9,16,11,ink)+P("M-16-15H16L9-7H-9Z",ink)) : bush(23,6,.27));
    }
    case "television":
      return slab + T(11,-10,
        E(0,0,18,7,"#95785c") + E(0,-3,18,7,cream) +
        L("M-12 0L0-55 12 0M-11-6L8-20H-8L11-6ZM-7-22L4-36H-4L7-22Z","#c75241",3) +
        L("M0-52V-69M-9-21H9M-5-37H5",ink,2.5) +
        E(0,-48,12,5,ink) + R(-12,-53,24,5,"#267e90") + E(0,-53,12,4,"#fff6cf") +
        R(-4,-60,8,6,"#e66243",1) + E(0,-69,3.4,3.4,"#ff5749") +
        '<g class="tv-waves">' + L("M-8-75Q-15-69-8-63M8-75Q15-69 8-63M-14-80Q-25-69-14-58M14-80Q25-69 14-58","#12697d",2.4) + "</g>") +
        P("M-36-24L-5-37 21-25-9-11Z","#fff7d9") + P("M-36-24L-9-11V14L-36 1Z","#ffbd65") +
        P("M-9-11L21-25V0L-9 14Z","#cd7341") +
        '<g transform="translate(-36 -21) skewY(25)">' + R(2,0,23,16,ink,3) +
        R(4,2,19,12,"#48bdbb",2) + P("M11 4L18 8 11 12Z","#fff7df") + "</g>" +
        L("M-7-8L18-20","#ffda8a",2.4) + P("M-3 11V-3L6-7V7Z",ink) + bush(28,1,.36) + bush(-27,8,.24);
    case "studio":
      return slab + house(0,0,.57,"blue","#ffebbd") + bush(30,4,.3) +
        T(5,-31,E(0,0,15,15,"#ffe2a6") + E(0,0,13,13,"#4b426e") + E(0,0,7,7,"#ea7382") +
          E(0,0,2,2,cream) + L("M-9-2Q-8-7-3-9","#bfb2ef",2)) +
        R(-33,-19,14,22,ink,2) + E(-26,-4,4.6,4.6,"#78bdd4") + E(-26,-13,2.4,2.4,cream);
    case "instruments":
      return slab + house(-6,-1,.55,"green") + bush(-28,6,.37) +
        T(19,-6,E(0,0,11,10,"#ab552d") + E(0,-2,11,10,"#ffae47") + E(4,-10,9,8,"#f69335") +
          L("M4-10L17-31",wood,5) + L("M13-30L18-27M16-35L21-32",ink,2.5) +
          E(1,-5,4,4,ink) + L("M-5 0L1 4M-2 2L17-30","#ffe4a0",1.2));
    case "university":
      return slab + house(-18, -9, .34, "blue", "#ffd893", 2) +
        house(19, -6, .35, "blue", "#f7bd78", 2) +
        R(-24,-29,48,37,"#c6824e") + R(-7,-17,14,24,ink,6) +
        many(6,i => T(-23+i*9,0,R(-2,-24,5,30,cream) + R(-3,-25,7,5,"#fff9e0"))) +
        P("M-31-26L0-48 31-26V-22H-31Z","#246080") +
        P("M-25-27L0-44 25-27Z","#ffe2a3") + E(0,-34,5,5,ink) +
        L("M0-37V-34L2-33",cream,1.4) + L("M-27 6H27M-31 11H31","#f9f0cf",4) +
        flag(0,-46) + bush(-35,3,.32) + bush(35,3,.32);
    case "lab":
      return slab + R(-10,-51,47,45,"#408e9d") + E(13,-6,24,10,"#408e9d") +
        many(3,i => T(13,-12-i*13,E(0,0,24,10,"#fffcde")+R(-24,-5,48,6,"#fffcde")+
          E(0,-5,24,9,"#57c6c4"))) +
        P("M-11-46A24 23 0 0 1 37-46Q15-29-11-46","#77dcde") +
        L("M-6-52Q-1-63 7-64","#caffff",3) +
        house(-16,1,.41,"green","#fdf4d7") + bush(28,4,.37) +
        T(-20,-26,E(0,0,12,12,"#184d61") +
          L("M-4-7H4M-2-7V-2L-6 6H6L2-2V-7M-3 2H3","#afffe4",2));
    case "institute":
      return slab + house(16,-9,.42,"green",cream,2) +
        P("M-35-43L-1-26 13-34V8L-1 15-35-2Z","#334575") +
        P("M-35-43L-1-26V15L-35-2Z","#606aa3") +
        P("M-35-43L-20-51 13-34-1-26Z","#fcf6d4") +
        many(3,i => T(0,10*i,L("M-31-34L-4-21M3-21L10-25","#a2e7fb",4))) +
        T(-13,-40,L("M0 0V-18M0-16L10-37",ink,3) +
          P("M-20-34Q-15-1 17-17Z","#ff9f4b") + L("M-20-34L17-17","#ffdc8c",4) +
          E(10,-37,3,3,"#ff8650")) + bush(-32,3,.34) + bush(19,7,.38);
    case "seaport":
      return slab + P("M-47-3L0 18 47-3V5L0 26-47 5Z", "#9c6947") +
        P("M-51 5L-18-9 45 13 5 31Z", "#42b8c9") +
        L("M-41-8L-3-24 38-7M-30-5L7-20", "#b78356", 4) +
        L("M-29-6L-18-53-6-6M-25-21H-10M-36-53H30", ink, 6) +
        L("M-29-6L-18-53-6-6M-36-54H30", "#ffbc31", 4) +
        L("M-35-55L-18-74 29-55M-18-74V-53M18-52V-35", ink, 2) +
        R(-29,-54,16,13,cream,2) + R(-26,-52,10,7,"#317793",1) +
        L("M10-27L18-36 26-27", ink, 1.5) + R(7,-29,22,12,"#cf4d33",2) +
        many(4, i => R(10+i*5,-27,2,8,"#ff9261")) +
        T(-1, 10, P("M-43-10H44L32 7H-29Z","#123f5c") +
          P("M-33 2H36L32 7H-29Z","#ec6b41") + L("M-42-10H43",cream,3) +
          R(-34,-24,16,13,"#fff7db",1) + R(-37,-27,22,5,"#245d72",1) +
          R(-30,-20,9,4,"#359ab1",1) + R(-30,-35,5,8,"#ce5237") +
          many(3,i=>T(i*17-14,-22,R(0,0,16,10,["#f47439","#159a8e","#f4b833"][i],1)+
            L("M4 2v6M8 2v6M12 2v6","#fff4c488",1.6))) +
          L("M-38 10h20m8 0h26m6 0h15", "#efffff",2));
    case "harbor":
      return slab + P("M-46-2L3 15 46-3V6L3 24-46 6Z", "#835240") +
        many(7, i => L(`M${-17-i*3} ${5+i*4}l30 11`, "#cc884c", 5)) +
        house(-14, -8, .38, "blue", "#ffdf88") +
        L("M19-8V-61L-21-46H37M16-19H25M23-9V-46", ink, 5) +
        L("M19-8V-61L-21-46H37", "#ffb638", 3) + L("M-13-46V-28", ink, 1.8) +
        R(-22, -31, 19, 13, "#dc573e", 2) + L("M-17-28v7M-11-28v7", cream, 1.5) +
        boat(20, 33, .71);
    case "tech":
      return slab + P("M-33-52L6-69 36-56 0-40Z", "#e8ffff") +
        P("M-33-52L0-40V10L-33-2Z", "#5098b1") +
        P("M0-40L36-56V-6L0 10Z", "#226281") +
        many(4, i => T(0, i*11, L("M-33-46L0-34 36-50", "#a9f6fc", 4) +
          L("M-33-42L0-30 36-46", "#f7f8e6", 2))) +
        P("M-24-54L5-65 25-57-3-46Z", "#40b590") + R(-8, -9, 9, 16, ink) +
        T(10,-59, L("M0 0V-18", ink, 2) + E(0,-18,3,3,"#fb795b")) +
        bush(-32, 6, .39) + bush(26, 6, .47);
    case "fab":
      return slab + many(3, i => T(3+i*11, -11+i*3,
        R(-5,-52,10,52,"#557386",2) + R(-6,-56,12,10,"#e77848",2) + R(-6,-52,12,3,cream))) +
        P("M-39-29L-3-46 38-31 0-13Z", "#f6ffff") +
        P("M-39-29L0-13V14L-39-1Z", "#f6cf84") +
        P("M0-13L38-31V-4L0 14Z", "#cf8045") +
        many(3,i => T(-31+i*11,i*4, R(-3,-34,11,8,"#29747e",2) +
          P("M0-34L13-40 20-37 8-31Z","#7ed8dc"))) +
        L("M-34-20L-5-8M6-9L34-22", "#317380", 6) +
        R(-29,-14,16,17,ink,2) + T(18,-12,L("M-8-4H8M-8 0H8M-8 4H8",cream,1.8) +
          R(-5,-6,10,12,"#137663",1) + R(-3,-3,6,6,"#94dc95",1));
    case "lighthouse":
      return slab + E(2, 1, 26, 10, "#e5aa66") +
        P("M-17 0L-9-53H9L17 0Q0 9-17 0", "#fffbe1") +
        P("M-13-34H13L15-20H-15Z", "#e9513c") +
        P("M3-53H9L17 0 5 4Z", "#8d452844") +
        R(-6, -13, 9, 16, wood, 3) + R(-14, -66, 28, 17, ink, 2) +
        R(-10, -63, 20, 10, "#ffe794") + P("M-18-66L0-81 18-66Z", "#e55d43") +
        L("M-18-49H18", ink, 4) + '<circle class="beacon" cy="-58" r="20" fill="#ffffa6" opacity=".6"/>';
    case "market":
      return slab + house(5, -6, .54, "green") +
        T(-20, -3, L("M-19 0V-22M19 11V-12", wood, 3) +
          many(6, i => T(-21 + i * 7, -25 + i * 2.5,
            P("M0 0L9-13 16-10 7 3V7L0 4Z", i % 2 ? "#fc5c40" : "#fff3c9"))) +
          L("M-18-5L18 8", wood, 8) +
          many(8, i => E(-18 + i * 5, -10 + i * 1.8, 3, 3, i % 2 ? "#ffc43b" : "#84c146")));
    case "library":
      return slab + house(0, -6, .61, "blue", "#fff9db", 2) +
        P("M-38-31L-18-44 4-15Z", cream) +
        many(4, i => T(-35 + i * 12, -30 + i * 5, R(-2, 0, 5, 28, "#fffde6"))) +
        L("M-38-1L4 16", "#b07849", 4);
    case "pier":
      return many(10, i => T(-i * 3, i * 4, P("M0 0L40 15 37 19-3 4Z", "#bb7847") +
        L("M0 0L39 15", "#f7ba71", 2))) +
        house(1, -8, .48, "blue") + boat(17, 47, .66);
    case "garden":
      return slab + E(0, 1, 39, 15, "#449767") +
        many(5, i => E(-24 + i * 12, -9 - (i % 2) * 9, 10, 15, i % 2 ? "#52b66a" : "#92cd48")) +
        P("M-38 0A38 47 0 0 1 38 0Q0 24-38 0", "#9dfff899", 'stroke="#247379" stroke-width="3"') +
        L("M-19 7Q-19-47 0-47Q19-47 19 7M0-47V12M-34-22Q0-5 34-22", "#f2fff3", 3);
    case "observatory":
      return slab + R(-32, -31, 64, 32, "#eac58b") + E(0, 0, 32, 11, "#eac58b") +
        P("M-36-30A36 34 0 0 1 36-30Q0-9-36-30", "#397499") +
        L("M-29-38Q-23-60-6-59", "#6db3cb", 4) +
        L("M8-43L39-72", ink, 13) + L("M33-74L43-64", "#ffba43", 6) +
        many(4, i => R(-25 + 15*i, -14, 6, 11, ink, 2));
    case "workshop":
      return slab + R(13, -65, 12, 45, "#9d5645") + R(10, -67, 18, 7, "#db7252") +
        house(0, -4, .57, "green", "#ffcf7e", level > 1 ? 2 : 1) +
        R(-31, -8, 14, 12, wood) + L("M-29-6L-19 2M-19-6L-29 2", cream, 1.6);
    case "office":
      return slab + house(0, -3, .61, "blue", "#faf1dc", 2);
    case "construction":
      return slab + L("M-33 0L-2 12 33-4 0-16Z", "#b4977a", 5) +
        L("M-28-1V-36M-3 9V-26M21-5V-50M-30-28L-3-18 20-30", wood, 4) +
        L("M-28-42H41M23-47V-5", "#f49823", 7) +
        L("M-28-44L22-58 43-44M-23-41V-24", ink, 2) +
        R(-32, -24, 17, 10, "#ae6137") + flag(22, -55);
    default:
      return house(0, 0, .6, "red");
  }
}

function diamond(width) {
  const x = width / 2, y = width / 4;
  return `M0 -${y}L${x} 0 0 ${y} -${x} 0Z`;
}

function entrance(plot) {
  return roadPlanner ? roadPlanner.gate(plot) : [plot.x, plot.y + plot.width / 4 + CityRoads.CLEARANCE + 2];
}

// Roads and walking routes share the same obstacle-aware paths. Every visible
// building gets a spoke to the central square; municipal plots also form a
// ring. A stroke never crosses a plot diamond, so houses stand beside streets.
function roads(land) {
  if (!roadPlanner) return "";
  const targets = new Map();
  for (const item of document.querySelectorAll("#buildings .poi[data-plot]")) {
    const code = item.dataset.plot;
    if (land.plots[code]) targets.set(code, land.plots[code]);
  }
  for (const id of ROAD_RING_IDS) {
    const code = land.buildings[id]?.plot;
    if (land.plots[code]) targets.set(code, land.plots[code]);
  }
  const groups = new Map(), seen = new Set();
  function add(points, region = -1) {
    if (!points || points.length < 2) return;
    const forward = points.map(p => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("L");
    const reverse = points.slice().reverse().map(p => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("L");
    const key = forward < reverse ? forward : reverse;
    if (seen.has(key)) return;
    seen.add(key);
    if (!groups.has(region)) groups.set(region, []);
    groups.get(region).push("M" + forward);
  }
  for (const shape of targets.values()) {
    const gate = roadPlanner.gate(shape);
    const hub = roadPlanner.hubFor([shape.x, shape.y]);
    if (Math.hypot(gate[0] - hub[0], gate[1] - hub[1]) > 2)
      add(roadPlanner.path(gate, hub), roadPlanner.regionAt([shape.x, shape.y]));
  }
  const ring = ROAD_RING_IDS.map(id => land.plots[land.buildings[id]?.plot]).filter(Boolean);
  if (ring.length > 2) {
    for (let i = 0; i < ring.length; i++)
      add(roadPlanner.path(roadPlanner.gate(ring[i]), roadPlanner.gate(ring[(i + 1) % ring.length])), -1);
  }
  for (const item of document.querySelectorAll("#buildings .temporary-site[data-site]")) {
    const camp = s.workplaces?.temporary?.[item.dataset.site];
    if (!camp) continue;
    add(roadPlanner.path(roadPlanner.gate(camp), roadPlanner.hubFor([camp.x, camp.y])),
      roadPlanner.regionAt([camp.x, camp.y]));
  }
  const art = d => L(d, "#9fba58", 24) + L(d, "#edc184", 20) + L(d, "#ffe2a5", 16) +
    P(d, "none", 'stroke="#f6ce8c" stroke-dasharray="3 13" stroke-width="3"');
  const regionIds = Object.keys(s.future?.regions || {});
  let out = "";
  const base = groups.get(-1) || [];
  if (base.length) out += `<g class="roads-base" clip-path="url(#inland)">${art(base.join(""))}</g>`;
  for (const [index, list] of groups) {
    if (index < 0 || !list.length || regionIds[index] === undefined) continue;
    out += `<g class="roads-region" data-region="${escapeText(regionIds[index])}" ` +
      `clip-path="url(#region-inland-${index})">${art(list.join(""))}</g>`;
  }
  return out;
}

function marker(y, name, color) {
  const w = name.length * 8.6 + 36;
  return T(0, y, '<g class="label"><g class="badge">' + R(-w/2,-15,w,30,"#fffff8",12) +
    P("M-6 13L0 20 6 13Z","#fffff8") + "</g>" + E(-w/2+14,0,4.7,4.7,color) +
    `<text x="7" y="5" font-size="15" font-weight="680" text-anchor="middle" fill="#203e40">${escapeText(name)}</text></g>`);
}

function escapeText(text) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}

const facultyColors = {scientist: "#605fbb", researcher: "#169687", inventor: "#2b6fa5"};
const tradeColors = {miner: "#4b647d", baker: "#b56742", smelter: "#b04432", refiner: "#286889", chipmaker: "#5a68c1", toolsmith: "#9c612a", stoker: "#b96436"};
const uniform = role => {
  const kind = s.builtins?.stoker === role ? "stoker" : role;
  return s.media?.roles[role] === "producer" ? "#bd5263" :
    facultyColors[s.science?.roles[role]] || tradeColors[kind] || colors[role];
};
function sprite(role,idx,student){
 const hair=["#774634","#392d39","#b3542f","#473449","#ad5423","#613845"][idx%6], skin=["#ffcb8c","#e5a56a","#ffd2aa","#bd7746"][idx%4], c=uniform(role)||"#4c8e91";
 const pants="#344d61", shoe="#223944";
 // Adult, slightly stylised proportions: head narrower than shoulders and
 // longer articulated legs. Only the six walkers in the world are posed;
 // the sidebar portraits keep the neutral rest pose.
 const leg=(x,side)=>T(x,-2,`<g class="walk-limb leg-${side}" data-limb="leg-${side}">`+
  R(-2.65,0,5.3,7,pants,2.35,'class="trouser-upper"')+
  T(0,6.4,`<g class="walk-limb shin-${side}" data-limb="shin-${side}">`+R(-2.45,0,4.9,6.2,pants,2.05,'class="trouser-lower"')+R(-2.95,5.15,7.25,3.5,shoe,1.7)+"</g>")+"</g>");
 const arm=(x,side)=>T(x,-22.3,`<g class="walk-limb arm-${side}" data-limb="arm-${side}">`+
  R(-2.2,0,4.4,7.1,c,2.2,'class="coat sleeve-upper"')+R(-2.1,6.35,4.2,5.9,c,2.05,'class="coat sleeve-lower"')+
  E(0,12.05,2.15,2.15,skin)+"</g>");
 const hat=student
  ? P("M-15.5-33.5L0-39.5 15.5-33.5 0-27.8Z",ink)+R(-8,-32.7,16,2.7,ink,1.1)+L("M11.5-34.2v8.2","#ffd442",1.6)+E(11.5,-25.4,1.3,1.3,"#ffd442")
  : role==="builder"||role==="miner"
   ? P("M-10.1-30.8Q-10-38.2 0-38.4T10.1-30.8Z","#ffd15a")+R(-12.6,-31.2,25.2,3.7,"#ffb834",1.85)+R(-1.5,-37.6,3,6,"#fff0a3",1.4)+R(-10.8,-30.4,21.6,1.1,"#ffffff4d",.5)
   : role==="farmer"
    ? R(-13,-30.2,26,3.8,"#f6ac2e",1.9)+P("M-8.7-29.6Q-8-37.2 0-37.2T8.7-29.6Z","#ffd159")+R(-8.6,-31.8,17.2,1.8,"#dd9325",.9)
    : "";
 const pin=role==="producer"?E(4.7,-13.2,1.6,1.6,"#ffe7a2"):"";
 const blossom=`<g class="season-outfit outfit-spring">`+E(4.8,-15.4,1.9,1.9,"#ffb8d1")+E(4.8,-18.1,1.6,1.6,"#ffe8f0")+E(2.2,-16.4,1.5,1.5,"#ffd5e3")+E(7.1,-16.7,1.4,1.4,"#ffe8f0")+E(5,-16.4,1.15,1.15,"#ffd15c")+`</g>`;
 const scarfAutumn=`<g class="season-outfit outfit-autumn">`+
  P("M-8.6-24.6Q-4.4-22.2 0-22.4T8.6-24.6L8.3-21.4Q4.2-19 0-19.4T-8.3-21.4Z","#dca244")+
  P("M-8.5-22.2L-4.4-21.1-5.2-10.2-8.7-11.2Z","#bd7e32")+L("M-7.8-21.2L-5.5-20.6","#ffe2a1",.8)+`</g>`;
 const scarfWinter=`<g class="season-outfit outfit-winter">`+
  P("M-8.8-25Q-4.5-22.2 0-22.6T8.8-25L8.5-20.9Q4.2-18.1 0-18.6T-8.5-21.3Z","#ef6b54")+
  P("M3.8-19.8L8.4-19.7 7-6.5 3.2-7.8Z","#cf4d48")+
  P("M4.5-17L7.7-16.9 7.4-14.2 4.2-14.5Z","#ffe0af")+P("M3.9-11.8L7-11.5 6.7-9 3.5-9.3Z","#ffe0af")+`</g>`;
 return `<g class="sprite" style="--skin:${skin};--coat:${c}">`+
  `<g class="sprite-body">`+arm(-9.2,"left")+arm(9.2,"right")+leg(-4.15,"left")+leg(4.15,"right")+
  R(-2.6,-25.8,5.2,6.5,skin,2.2)+
  R(-8.6,-23.4,17.2,21.8,c,5.3,'class="coat coat-body"')+
  R(-6.8,-22.4,3.8,16.2,"#ffffff24",1.8)+R(-1.6,-22.6,3.2,12.7,"#fff1c2",1.4)+
  R(-8.5,-8.3,17,4.2,"#1534442e",1.6)+pin+blossom+scarfAutumn+scarfWinter+
  `<g class="walker-head">`+R(-7.9,-36.4,15.8,14,skin,5.4)+E(-8,-28.2,1.7,2.2,skin)+
  R(-8.9,-36.4,17.8,8.4,hair,4.4)+R(-8.9,-30.4,3.4,8,hair,1.4)+P("M-1.6-35Q3.4-36 7.3-31L5.7-29.4Q2.8-32.2 -1.6-30.2Z","#ffffff26")+hat+
  E(-3.2,-27.7,1.05,1.55,ink)+E(3.2,-27.7,1.05,1.55,ink)+E(-2.9,-28.1,.38,.38,"#ffffffcc")+E(3.5,-28.1,.38,.38,"#ffffffcc")+
  E(-5.1,-25.2,1.2,.7,"#e88c7d55")+E(5.1,-25.2,1.2,.7,"#e88c7d55")+
  L("M-1.4-24.2Q.4-23 2.2-24.2","#965640",.95)+
  `</g></g></g>`;
}
function avatar(role,idx,student){const c=uniform(role)||"#4c8e91";return `<span class="ava" style="background:${c}26"><svg viewBox="-19 -41 38 56">${sprite(role,idx,student)}</svg></span>`}
