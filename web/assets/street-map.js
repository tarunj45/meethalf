let libraryPromise;

function library() {
  if (!libraryPromise) {
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = '/assets/vendor/maplibre-gl.css';
    document.head.append(css);
    libraryPromise = import('./vendor/maplibre-gl.mjs').then(module => {
      module.setWorkerUrl(new URL('./vendor/maplibre-gl-worker.mjs', import.meta.url).href);
      return module;
    }).catch(error => { libraryPromise = undefined; throw error; });
  }
  return libraryPromise;
}

const toLngLat = point => [point[1], point[0]];
const defaultCenter = [20.5937, 78.9629];

export async function createStreetMap(container, status, handlers) {
  const {Map, Marker, NavigationControl, ScaleControl, LngLatBounds} = await library();
  const prefersDark = () => document.documentElement.dataset.theme === 'dark';
  const style = () => 'https://tiles.openfreemap.org/styles/' + (prefersDark() ? 'dark' : 'liberty');
  const map = new Map({
    container, style:style(), center:toLngLat(handlers.initial || defaultCenter),
    zoom:handlers.initial ? 12 : 4, maxZoom:19, cooperativeGestures:true
  });
  map.addControl(new NavigationControl({visualizePitch:true}),'top-right');
  map.addControl(new ScaleControl({unit:'metric'}),'bottom-left');
  const markers = [];
  let pending, selection, pickMarker, lastFit, dark = prefersDark();
  let route, rings, styleReady=false;
  let changed = () => {};
  map.on('load', () => { status('Street map ready.'); changed(); });
  map.on('style.load',()=>{styleReady=true; renderJourney();});
  map.on('error', () => status('The map provider could not load part of the map. You can still enter coordinates.'));
  map.on('click', event => {
    if (!pending) return;
    const target = pending;
    pending = null;
    map.getCanvas().style.cursor = '';
    const point = [Number(event.lngLat.lat.toFixed(6)),Number(event.lngLat.wrap().lng.toFixed(6))];
    selection = {target, point};
    pickMarker?.remove();
    pickMarker = new Marker({color:'#7fae36'}).setLngLat(toLngLat(point)).addTo(map);
    handlers.picked(target,point);
  });

  function marker(point, title, color, emphasized) {
    const pin = document.createElement('div');
    pin.className = 'street-pin' + (emphasized ? ' selected' : '');
    pin.style.setProperty('--pin',color);
    const label = document.createElement('span');
    label.textContent = title;
    pin.append(label);
    markers.push(new Marker({element:pin,anchor:'center'}).setLngLat(toLngLat(point)).addTo(map));
  }

  function update({origin, venues, chosen, final}) {
    while (markers.length) markers.pop().remove();
    if (selection && (final || (selection.target==='origin' && origin?.point?.every((p,i)=>p===selection.point[i])))) {
      pickMarker?.remove();
      selection=null;
    }
    if (origin?.point) marker(origin.point,'Your origin',origin.color,false);
    const unique = new Set();
    const points = origin?.point ? [origin.point] : [];
    for (const venue of [...(final ? [final] : []),...venues]) {
      if (!venue.point || unique.has(venue.id)) continue;
      unique.add(venue.id);
      marker(venue.point,venue.name,venue.id===chosen || venue.id===final?.id ? '#d6fa89' : '#9bad91',venue.id===chosen || venue.id===final?.id);
      points.push(venue.point);
    }
    if (points.length && !selection && !pending) {
      const fitKey = points.map(p=>p.join(',')).sort().join(';');
      if (fitKey === lastFit) return;
      lastFit = fitKey;
      if (points.length===1) map.easeTo({center:toLngLat(points[0]),zoom:13,duration:350});
      else {
        const bounds = new LngLatBounds();
        for (const point of points) bounds.extend(toLngLat(point));
        map.fitBounds(bounds,{padding:70,maxZoom:14,duration:350});
      }
    }
  }

  function renderJourney() {
    if (!styleReady) return;
    const routeFeatures=route ? [{type:'Feature', geometry:route, properties:{}}] : [];
    const features=[...(rings?.features || [])].sort((a,b)=>b.properties.minutes-a.properties.minutes);
    for (const [name,data] of [['time-rings',features],['private-route',routeFeatures]]) {
      const collection={type:'FeatureCollection',features:data};
      const source=map.getSource(name);
      if (source) source.setData(collection);
      else map.addSource(name,{type:'geojson',data:collection});
    }
    if (!map.getLayer('time-rings')) {
      map.addLayer({id:'time-rings',source:'time-rings',type:'fill',paint:{
        'fill-color':['match',['get','minutes'],15,'#2d8a56',30,'#287acc',45,'#d17222','#7663c2'],
        'fill-opacity':0.23,'fill-outline-color':'#5366bb'}});
      map.addLayer({id:'private-route',source:'private-route',type:'line',paint:{
        'line-color':'#076ed3','line-width':5}});
    }
  }

  function fitJourney(features) {
    const bounds=new LngLatBounds();
    for (const point of features) bounds.extend(point);
    if (!bounds.isEmpty()) map.fitBounds(bounds,{padding:60,maxZoom:15,duration:350});
  }

  return {
    update,
    loaded: callback => { changed=callback; if (map.loaded()) changed(); },
    pick: target => {
      pending=target;
      map.getCanvas().style.cursor='crosshair';
      status(target==='origin'?'Click the map to place your starting point.':'Click the map to place the venue.');
    },
    syncTheme: () => { if(prefersDark()!==dark){dark=prefersDark();styleReady=false;map.setStyle(style(),{diff:false});} },
    center: point => map.easeTo({center:toLngLat(point),zoom:13,duration:350}),
    setRoute: (geometry,fit=true)=>{route=geometry; renderJourney(); if (geometry && fit) fitJourney(geometry.coordinates);},
    setRings: collection=>{
      rings=collection;
      renderJourney();
      if (collection) fitJourney(collection.features.flatMap(feature=>
        feature.geometry.coordinates.flat(feature.geometry.type==='Polygon' ? 1 : 2)));
    },
    resize: ()=>map.resize(),
    close: () => map.remove()
  };
}
