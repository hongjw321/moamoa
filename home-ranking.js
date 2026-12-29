(function(){
  "use strict";
  const grid=document.querySelector(".home-card-rank .rankitems");
  if(!grid)return;
  const cards=Array.from(grid.querySelectorAll(":scope > div"));
  const status=document.getElementById("homeRankStatus");
  let rankArtwork=cards.map((card,index)=>{
    const current=card.querySelector("img")?.getAttribute("src")||"";
    const defaults=["assets/tori.svg","assets/mongi.svg","assets/paenggu.svg"];
    return current&&!defaults.includes(current)?current:"";
  });
  let configuredRanking=[];
  let configuredCharacters=[];
  const safeImage=value=>typeof value==="string"&&(/^https:\/\//i.test(value)||/^assets\/[a-zA-Z0-9_.-]+$/.test(value))?value:"";
  const setStatus=value=>{if(status)status.textContent=value||"";};
  function render(){
    const catalogue=typeof window.MOAMOA_CHARACTER_CATALOG==="function"?window.MOAMOA_CHARACTER_CATALOG():[];
    const byId=new Map((Array.isArray(catalogue)?catalogue:[]).map(item=>[String(item.id),item]));
    const settingsById=new Map(configuredCharacters.map(item=>[String(item.id),item]));
    cards.forEach((card,index)=>{
      const id=String(configuredRanking[index]||"");
      const baseCharacter=byId.get(id)||{};
      const savedCharacter=settingsById.get(id)||{};
      const character=Object.keys(savedCharacter).length?{...baseCharacter,...savedCharacter}:baseCharacter;
      if(!id||!character){card.hidden=true;return;}
      const name=String(character.name||id);
      const rarity=String(character.rarity||"");
      const image=card.querySelector("img");
      const nameNode=card.querySelector("b");
      const metaNode=card.querySelector("small");
      const medal=card.querySelector(".rank-medal");
      card.hidden=false;card.dataset.characterId=id;
      if(medal)medal.textContent=String(index+1);
      if(image){
        image.alt=name;
        const src=safeImage(character.image_url)||safeImage(character.img)||safeImage(rankArtwork[index]);
        if(src){if(image.getAttribute("src")!==src)image.setAttribute("src",src);image.hidden=false;}
        else{image.removeAttribute("src");image.hidden=true;}
      }
      if(nameNode)nameNode.textContent=name;
      if(metaNode)metaNode.textContent=rarity||"추천 캐릭터";
      card.title=name+" · 모아모아 추천 캐릭터";
    });
    grid.setAttribute("aria-label","관리자가 직접 지정한 추천 캐릭터 순위");
    grid.classList.add("rank-ready");
    setStatus("모아모아가 직접 선정한 추천 캐릭터");
  }
  document.addEventListener("moamoa:site-design-applied",event=>{
    const settings=event.detail?.settings||{};
    const homeArt=settings.home_art||{};
    rankArtwork=cards.map((_,index)=>safeImage(homeArt["rank_"+(index+1)]));
    configuredRanking=Array.isArray(settings.home_ranking)?settings.home_ranking.slice(0,3).map(value=>String(value||"")):["tori","mongi","paenggu"];
    const artwork=settings.character_art&&typeof settings.character_art==="object"?settings.character_art:{};
    configuredCharacters=Array.isArray(settings.characters)?settings.characters.map(item=>({...item,image_url:item.image_url||artwork[String(item.id)]||""})):[];
    render();
  });
  document.addEventListener("moamoa:character-catalog-ready",render);
  document.addEventListener("moamoa:character-catalog-error",render);
  render();
})();