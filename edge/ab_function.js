// CloudFront Function (viewer-request). Sticky A/B assignment without Math.random().
function hash(s) {
  var h = 5381;
  for (var i = 0; i < s.length; i++) { h = ((h << 5) + h + s.charCodeAt(i)) >>> 0; }
  return h;
}

function handler(event) {
  var request = event.request;
  var cookies = request.cookies || {};
  var variant;
  if (cookies.exp_group && (cookies.exp_group.value === 'control' || cookies.exp_group.value === 'treatment-v2')) {
    variant = cookies.exp_group.value;
  } else {
    var id = (request.headers['x-forwarded-for'] ? request.headers['x-forwarded-for'].value : '') +
             (request.headers['user-agent'] ? request.headers['user-agent'].value : '');
    variant = hash(id) % 2 === 0 ? 'control' : 'treatment-v2';
  }
  request.headers['x-experiment-group'] = { value: variant };
  request.cookies = request.cookies || {};
  request.cookies.exp_group = { value: variant };
  return request;
}
