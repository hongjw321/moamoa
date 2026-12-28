(function(){
  "use strict";
  const grid=document.querySelector(".home-card-rank .rankitems");
  if(!grid)return;
  const cards=Array.from(grid.querySelectorAll(":scope > div"));
  const status=document.getElementById("homeRankStatus");
  let loading=false,reloadRequested=false,requestVersion=0;
  let rankArtwork=cards.map((card,index)=>{
    const current=card.querySelector("img")?.getAttribute("src")||"";
    const defaults=["assets/tori.svg","assets/mongi.svg","assets/paenggu.svg"];
    return current&&!defaults.includes(current)?current:"";
  });
  const setStatus=value=>{if(status)status.textContent=value||"";};
  const safeImage=value=>typeof value==="string"&&(/^https:\/\//i.test(value)||/^assets\/[a-zA-Z0-9_.-]+$/.test(value))?value:"";
  const starter=[
    {id:"tori",name:"토리",rarity:"전설",image:"assets/tori.svg"},
    {id:"mongi",name:"몽이",rarity:"희귀",image:"assets/mongi.svg"},
    {id:"paenggu",name:"팽구",rarity:"일반",image:"assets/paenggu.svg"}
  ];
  function showStarterRanking(message){
    cards.forEach((card,index)=>{
      const item=starter[index];
      if(!item)return;
      card.hidden=false;
      card.dataset.characterId=item.id;
      const image=card.querySelector("img");
      const nameNode=card.querySelector("b");
      const metaNode=card.querySelector("small");
      const medal=card.querySelector(".rank-medal");
      if(medal)medal.textContent=String(index+1);
      if(image){
        image.alt=item.name;
        const src=safeImage(rankArtwork[index])||item.image;
        if(image.getAttribute("src")!==src)image.setAttribute("src",src);
        image.hidden=false;
      }
      if(nameNode)nameNode.textContent=item.name;
      if(metaNode)metaNode.textContent=item.rarity;
      card.title=item.name+" · 기본 추천 캐릭터";
    });
    grid.classList.add("rank-ready");
    setStatus(message);
  }
  async function load(){
    const client=window.MOAMOA_CLOUD&&window.MOAMOA_CLOUD.client;
    if(!client||typeof client.rpc!=="function"){showStarterRanking("인기 순위 연결 전 · 기본 추천 캐릭터");return;}
    if(loading){reloadRequested=true;return;}
    loading=true;
    const version=++requestVersion;
    try{
      const {data,error}=await client.rpc("get_character_popularity");
      if(version!==requestVersion)return;
      if(error)throw error;
      const rows=(Array.isArray(data)?data:[]).filter(row=>{const id=String(row?.character_id||"");const count=Number(row?.owner_count);return /^[a-zA-Z0-9_-]{1,60}$/.test(id)&&Number.isSafeInteger(count)&&count>=1;}).slice(0,3);
      if(!rows.length){showStarterRanking("아직 인기 순위를 집계할 데이터가 없어 기본 캐릭터를 보여드려요.");return;}
      const catalogue=typeof window.MOAMOA_CHARACTER_CATALOG==="function"?window.MOAMOA_CHARACTER_CATALOG():[];
      const byId=new Map((Array.isArray(catalogue)?catalogue:[]).map(item=>[item.id,item]));
      cards.forEach((card,index)=>{
        const row=rows[index];
        if(!row){card.hidden=true;return;}
        const id=String(row.character_id||"");
        const count=Number(row.owner_count);
        const character=byId.get(id)||{};
        const name=String(character.name||id);
        const rarity=String(character.rarity||"");
        const image=card.querySelector("img");
        const nameNode=card.querySelector("b");
        const metaNode=card.querySelector("small");
        const medal=card.querySelector(".rank-medal");
        card.hidden=false;
        card.dataset.characterId=id;
        if(medal)medal.textContent=String(index+1);
        if(image){
          image.alt=name;
          const src=safeImage(rankArtwork[index])||safeImage(character.img);
          if(src){
            if(image.getAttribute("src")!==src)image.setAttribute("src",src);
            image.hidden=false;
          }else{
            image.removeAttribute("src");
            image.hidden=true;
          }
        }
        if(nameNode)nameNode.textContent=name;
        if(metaNode)metaNode.textContent=(rarity?rarity+" · ":"")+count.toLocaleString("ko-KR")+"명 보유";
        card.title=name+" · 보유 회원 "+count.toLocaleString("ko-KR")+"명";
      });
      grid.setAttribute("aria-label","보유 회원 수 기준 인기 캐릭터 순위");
      grid.classList.add("rank-ready");
      setStatus("보유 회원 수 기준 · 동률은 캐릭터 ID 순");
    }catch(error){
      if(version!==requestVersion)return;
      console.error("MOAMOA popularity ranking load failed:",error);
      showStarterRanking("실제 순위를 불러오지 못해 기본 추천 캐릭터를 표시하고 있어요.");
    }finally{
      loading=false;
      if(reloadRequested){
        reloadRequested=false;
        load();
      }
    }
  }
  document.addEventListener("moamoa:site-design-applied",event=>{
    const homeArt=event.detail?.settings?.home_art||{};
    rankArtwork=cards.map((_,index)=>safeImage(homeArt["rank_"+(index+1)]));
    requestVersion++;
    load();
  });
  document.addEventListener("moamoa:cloud-ready",load);
  document.addEventListener("moamoa:auth-session",load);
  document.addEventListener("moamoa:character-catalog-ready",load);
  document.addEventListener("moamoa:character-catalog-error",load);
  document.addEventListener("moamoa:cloud-error",()=>{
    requestVersion++;
    showStarterRanking("인기 순위를 불러오지 못해 기본 추천 캐릭터를 표시하고 있어요.");
  });
  load();
})();