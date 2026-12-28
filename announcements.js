(async function(){
  const section=document.getElementById("announcements"),feed=document.getElementById("announcementFeed");
  const client=window.MOAMOA_CLOUD&&window.MOAMOA_CLOUD.client;if(!client)return;
  try{
    const {data,error}=await client.from("announcements").select("title,body,published_at,created_at,announcement_type,character_id,image_url").eq("is_published",true).order("published_at",{ascending:false}).limit(20);
    if(error)throw error;const items=Array.isArray(data)?data:[];
    const latest=items.find(item=>item.announcement_type==="character_news");
    if(latest){const card=document.querySelector(".home-card-new");if(card){
      const heading=card.querySelector("h2"),lead=card.querySelector(".new-card-lead"),caption=card.querySelector(".new-card-caption"),link=card.querySelector(".home-card-copy a"),art=card.querySelector(".new-character-slot");
      if(heading)heading.textContent=latest.title||"NEW 캐릭터 출시!";
      if(lead)lead.textContent=String(latest.body||"").slice(0,100);
      if(caption)caption.textContent=latest.character_id?"새로운 친구를 만나보세요":"모아모아의 새로운 소식을 확인해 보세요";
      if(link&&latest.character_id)link.href="character.html?id="+encodeURIComponent(latest.character_id);
      if(art&&latest.image_url){art.src=latest.image_url;art.alt=latest.title||"신규 캐릭터";art.hidden=false;}
      card.dataset.newsUpdated=latest.published_at||latest.created_at||"";
    }}
    if(!section||!feed)return;const notices=items.filter(item=>!item.announcement_type||item.announcement_type==="notice").slice(0,5);if(!notices.length)return;
    notices.forEach(item=>{const card=document.createElement("article");card.className="announcement-card";const h=document.createElement("h3");h.textContent=item.title||"공지사항";const time=document.createElement("time"),stamp=item.published_at||item.created_at;time.textContent=stamp?new Date(stamp).toLocaleDateString("ko-KR"):"";const body=document.createElement("p");body.textContent=item.body||"";card.append(h,time,body);feed.append(card);});section.hidden=false;
  }catch(error){console.error("MOAMOA announcements load failed:",error);}
})();