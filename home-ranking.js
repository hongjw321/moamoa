(function(){
  "use strict";
  const grid=document.querySelector(".home-card-rank .rankitems");
  if(!grid)return;
  const cards=Array.from(grid.querySelectorAll(":scope > div"));
  let configuredRanking=[];
  let configuredCharacters=[];
  const safeImage=value=>typeof value==="string"&&(/^https:\/\//i.test(value)||/^assets\/[a-zA-Z0-9_.-]+$/.test(value))?value:"";
  function render(){
    const settingsById=new Map(configuredCharacters.map(item=>[String(item.id),item]));
    cards.forEach((card,index)=>{
      const id=String(configuredRanking[index]||"");
      const character=settingsById.get(id)||{};
      if(!id||!Object.keys(character).length){card.hidden=true;return;}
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
        const src=safeImage(character.image_url)||safeImage(character.img);
        if(src){if(image.getAttribute("src")!==src)image.setAttribute("src",src);image.hidden=false;}
        else{image.removeAttribute("src");image.hidden=true;}
      }
      if(nameNode)nameNode.textContent=name;
      if(metaNode)metaNode.textContent=rarity||"추천 캐릭터";
      card.title=name+" · 모아모아 추천 캐릭터";
    });
    grid.setAttribute("aria-label","관리자가 직접 지정한 추천 캐릭터 순위");
    grid.classList.add("rank-ready");
  }
  function applySettings(settings){
    if(!settings||typeof settings!=="object")return;
    configuredRanking=Array.isArray(settings.home_ranking)?settings.home_ranking.slice(0,3).map(value=>String(value||"")):["tori","mongi","paenggu"];
    const artwork=settings.character_art&&typeof settings.character_art==="object"?settings.character_art:{};
    configuredCharacters=Array.isArray(settings.characters)?settings.characters.map(item=>({...item,image_url:item.image_url||artwork[String(item.id)]||""})):[];
    render();
  }
  document.addEventListener("moamoa:site-design-applied",event=>applySettings(event.detail?.settings||{}));
  document.addEventListener("moamoa:character-catalog-ready",render);
  document.addEventListener("moamoa:character-catalog-error",render);
  const initialSettings=window.MOAMOA_SITE_DESIGN?.getSettings?.();
  if(initialSettings&&Object.keys(initialSettings).length)applySettings(initialSettings);
  else render();
})();