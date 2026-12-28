(async function(){
  const section=document.getElementById("announcements"),feed=document.getElementById("announcementFeed");
  const client=window.MOAMOA_CLOUD&&window.MOAMOA_CLOUD.client;if(!client)return;
  try{
    const {data,error}=await client.from("announcements")
      .select("title,body,published_at,created_at,announcement_type,character_id,image_url,publish_at,show_teaser,new_until")
      .eq("is_published",true).order("published_at",{ascending:false}).limit(40);
    if(error)throw error;
    const items=Array.isArray(data)?data:[],now=Date.now();
    const news=items.filter(item=>item.announcement_type==="character_news");
    const active=news.filter(item=>!item.publish_at||new Date(item.publish_at).getTime()<=now)
      .sort((a,b)=>new Date(b.publish_at||b.published_at||b.created_at||0)-new Date(a.publish_at||a.published_at||a.created_at||0));
    const upcoming=news.filter(item=>item.show_teaser===true&&item.publish_at&&new Date(item.publish_at).getTime()>now)
      .sort((a,b)=>new Date(a.publish_at)-new Date(b.publish_at));
    const chosen=upcoming[0]||active[0];
    if(chosen){
      const card=document.querySelector(".home-card-new");
      if(card){
        const heading=card.querySelector(".new-card-title"),lead=card.querySelector(".new-card-lead"),caption=card.querySelector(".new-card-caption");
        const link=card.querySelector(".home-card-copy a"),art=card.querySelector(".new-character-slot"),badge=card.querySelector(".new-card-badge");
        const isUpcoming=!!upcoming.length&&chosen===upcoming[0];
        const publishDate=chosen.publish_at?new Date(chosen.publish_at):null;
        const newUntil=chosen.new_until?new Date(chosen.new_until).getTime():0;
        const showNew=!isUpcoming&&!!chosen.new_until&&newUntil>now;
        if(heading)heading.textContent=chosen.title||"NEW 캐릭터 출시!";
        if(lead)lead.textContent=String(chosen.body||"").slice(0,100);
        if(caption)caption.textContent=isUpcoming
          ?"출시 예정 · "+(publishDate?publishDate.toLocaleDateString("ko-KR"):"곧 만나요")
          :showNew?"새로운 친구가 찾아왔어요!":"모아모아 캐릭터 소식을 확인해 보세요";
        if(badge){badge.hidden=!showNew&&!isUpcoming;badge.textContent=isUpcoming?"출시 예정":"NEW";}
        if(link){
          link.href=chosen.character_id?"character.html?id="+encodeURIComponent(chosen.character_id):"collection.html";
          link.textContent=isUpcoming?"출시 예정 캐릭터 보기":"신규 캐릭터 보기";
        }
        const catalogue=typeof window.MOAMOA_CHARACTER_CATALOG==="function"?window.MOAMOA_CHARACTER_CATALOG():[];
        const character=Array.isArray(catalogue)?catalogue.find(item=>String(item.id)===String(chosen.character_id)):null;
        const artwork=chosen.image_url||(character&&character.img)||"";
        if(art&&artwork){art.src=artwork;art.alt=chosen.title||"신규 캐릭터";art.hidden=false;}
        card.dataset.newsUpdated=chosen.publish_at||chosen.published_at||chosen.created_at||"";
      }
    }
    if(!section||!feed)return;
    const notices=items.filter(item=>(!item.announcement_type||item.announcement_type==="notice")&&(!item.publish_at||new Date(item.publish_at).getTime()<=now)).slice(0,5);
    if(!notices.length)return;
    notices.forEach(item=>{
      const node=document.createElement("article");node.className="announcement-card";
      const h=document.createElement("h3");h.textContent=item.title||"공지사항";
      const time=document.createElement("time"),stamp=item.publish_at||item.published_at||item.created_at;
      time.textContent=stamp?new Date(stamp).toLocaleDateString("ko-KR"):"";
      const body=document.createElement("p");body.textContent=item.body||"";
      node.append(h,time,body);feed.append(node);
    });
    section.hidden=false;
  }catch(error){console.error("MOAMOA announcements load failed:",error);}
})();
