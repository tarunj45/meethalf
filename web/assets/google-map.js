let loader;
const position = ([lat, lng]) => ({lat, lng});
const modes = {drive:'DRIVING', walk:'WALKING', cycle:'BICYCLING'};

function loadGoogle(key) {
  if (globalThis.google?.maps?.importLibrary) return Promise.resolve();
  if (!loader) {
    loader = new Promise((resolve, reject) => {
      const script=document.createElement('script');
      const cleanup=()=>{clearTimeout(timeout); delete globalThis.meethalfGoogleReady; delete globalThis.gm_authFailure;};
      const failure=()=>{cleanup(); script.remove(); reject(new Error('Google Maps could not load.'));};
      const timeout=setTimeout(failure,15000);
      globalThis.meethalfGoogleReady=()=>{cleanup(); resolve();};
      globalThis.gm_authFailure=failure;
      script.src='https://maps.googleapis.com/maps/api/js?'+new URLSearchParams({
        key, v:'quarterly', loading:'async', auth_referrer_policy:'origin', callback:'meethalfGoogleReady'
      });
      script.async=true;
      script.referrerPolicy='origin';
      script.onerror=failure;
      document.head.append(script);
    }).catch(error=>{loader=undefined; throw error;});
  }
  return loader;
}

export async function createGoogleMap(container, status, handlers, key) {
  await loadGoogle(key);
  const {Map, Polyline}=await google.maps.importLibrary('maps');
  const {Marker}=await google.maps.importLibrary('marker');
  const map=new Map(container,{
    center:position(handlers.initial || [20.5937,78.9629]),
    zoom:handlers.initial ? 13 : 4, streetViewControl:false, mapTypeControl:false
  });
  const markers=[];
  let pickTarget, picked, fitKey, line;
  const click=map.addListener('click', event=>{
    if (!pickTarget || !event.latLng) return;
    const target=pickTarget;
    pickTarget=null;
    map.setOptions({draggableCursor:null});
    const point=[event.latLng.lat(),event.latLng.lng()].map(value=>Number(value.toFixed(6)));
    picked?.setMap(null);
    picked=new Marker({map,position:position(point),title:target==='origin'?'Selected origin':'Selected venue'});
    handlers.picked(target,point);
  });

  function update({origin, venues, chosen, final}) {
    while (markers.length) markers.pop().setMap(null);
    const pins=new globalThis.Map();
    if (origin?.point) pins.set('origin',{name:'Your origin',point:origin.point});
    for (const venue of [...venues,...(final ? [final] : [])]) if (venue.point) pins.set(venue.id,venue);
    if (final) {picked?.setMap(null); pickTarget=null;}
    const bounds=new google.maps.LatLngBounds();
    for (const [id,pin] of pins) {
      const point=position(pin.point);
      bounds.extend(point);
      markers.push(new Marker({map,position:point,title:pin.name,
        label:id===chosen || id===final?.id ? '✓' : undefined}));
    }
    const key=[...pins.values()].map(pin=>pin.point.join(',')).sort().join(';');
    if (key && key!==fitKey && !pickTarget) {
      fitKey=key;
      if (pins.size===1) {map.setCenter(bounds.getCenter()); map.setZoom(13);}
      else map.fitBounds(bounds,70);
    }
  }

  return {
    update,
    pick:target=>{pickTarget=target; map.setOptions({draggableCursor:'crosshair'}); status('Choose a point on the map.');},
    center:point=>{map.panTo(position(point)); map.setZoom(13);},
    syncTheme:()=>{},
    resize:()=>{},
    setRoute:(geometry,fit=true)=>{
      line?.setMap(null);
      if (!geometry) return;
      const path=geometry.coordinates.map(([lng,lat])=>({lat,lng}));
      line=new Polyline({map,path,strokeColor:'#1769cf',strokeOpacity:0.9,strokeWeight:6});
      const bounds=new google.maps.LatLngBounds();
      path.forEach(point=>bounds.extend(point));
      if (fit && !bounds.isEmpty()) map.fitBounds(bounds,65);
    },
    async getRoute(origin, destination, mode) {
      const {Route}=await google.maps.importLibrary('routes');
      const {routes}=await Route.computeRoutes({
        origin:position(origin), destination:position(destination), travelMode:modes[mode],
        fields:['path','distanceMeters','durationMillis','warnings'],
        ...(mode==='drive' ? {routingPreference:'TRAFFIC_AWARE'} : {})
      });
      const route=routes?.[0];
      if (!route?.path?.length) throw new Error('Google Maps did not find a route.');
      return {geometry:{type:'LineString',coordinates:route.path.map(point=>[point.lng,point.lat])},
        kilometers:route.distanceMeters/1000,minutes:route.durationMillis/60000,
        source:'Google Maps'+(mode==='drive'?' · traffic-aware estimate':''),
        warnings:route.warnings || []};
    },
    close:()=>{click.remove(); line?.setMap(null); markers.forEach(marker=>marker.setMap(null)); picked?.setMap(null);}
  };
}
