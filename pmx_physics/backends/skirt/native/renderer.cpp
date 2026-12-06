#include "renderer_common.hpp"

// Support values on four image-plane directions in the reference bone's local coordinates.
// The same axes, unscaled by the camera, are used for every frame and candidate.
struct Contour {
    std::array<double,4> low, high, sum{};
    size_t count = 0;
    Contour() {
        low.fill(std::numeric_limits<double>::infinity());
        high.fill(-std::numeric_limits<double>::infinity());
    }
    void include(const std::array<double,4>& values) {
        for (size_t i = 0; i < values.size(); ++i) {
            low[i] = std::min(low[i], values[i]);
            high[i] = std::max(high[i], values[i]);
            sum[i] += values[i];
        }
        ++count;
    }
    void write(std::ostream& out) const {
        for (size_t i = 0; i < low.size(); ++i) {
            if (i) out << ',';
            out << low[i] << ',' << high[i] << ',' << sum[i] / count;
        }
    }
};

void writeContourSample(const V* positions, size_t count, const V* rest, float hemCutoff,
                        const glm::mat4& inverse, const Camera& camera) {
    Contour all, hem;
    constexpr double diagonal = .7071067811865475244;
    for (size_t i = 0; i < count; ++i) {
        V local = V(inverse * glm::vec4(positions[i],1));
        double x = glm::dot(local,camera.right), y = glm::dot(local,camera.up);
        if (!std::isfinite(x) || !std::isfinite(y)) throw std::runtime_error("Non-finite bone-local skirt contour");
        std::array<double,4> values = {x, y, (x+y)*diagonal, (x-y)*diagonal};
        all.include(values);
        if (rest[i].y <= hemCutoff) hem.include(values);
    }
    if (!all.count || !hem.count) throw std::runtime_error("No skirt contour vertices");
    std::cout << std::setprecision(9) << "signature_sample=";
    all.write(std::cout);
    std::cout << ',';
    hem.write(std::cout);
    std::cout << '\n';
}

void drawLeg(Canvas& canvas,const Camera& cam,saba::MMDRigidBody& body,ViewBounds* bounds=nullptr){
    auto shape=body.GetRigidBody()->getCollisionShape();
    float r=0,h=0;
    auto tr=body.GetTransform();
    auto paint=[&](V a,V b,V c){
        a=V(tr*glm::vec4(a,1)); b=V(tr*glm::vec4(b,1)); c=V(tr*glm::vec4(c,1));
        if(bounds){bounds->include(cam,a);bounds->include(cam,b);bounds->include(cam,c);return;}
        canvas.triangle(cam.project(a),cam.project(b),cam.project(c),V(241,168,107)*shade(a,b,c,cam.eye));
    };
    if(shape->getShapeType()==BOX_SHAPE_PROXYTYPE){
        auto half=static_cast<const btBoxShape*>(shape)->getHalfExtentsWithMargin();
        V points[8];
        for(int i=0;i<8;++i) points[i]=V((i&1?1:-1)*half.x(),(i&2?1:-1)*half.y(),(i&4?1:-1)*half.z());
        for(auto f: {Face{0,1,3},Face{0,3,2},Face{4,6,7},Face{4,7,5},Face{0,4,5},Face{0,5,1},
                     Face{2,3,7},Face{2,7,6},Face{0,2,6},Face{0,6,4},Face{1,5,7},Face{1,7,3}})
            paint(points[f[0]],points[f[1]],points[f[2]]);
        return;
    }
    if(shape->getShapeType()==CAPSULE_SHAPE_PROXYTYPE){
        auto capsule=static_cast<const btCapsuleShape*>(shape);
        r=capsule->getRadius(); h=capsule->getHalfHeight();
    }else if(shape->getShapeType()==SPHERE_SHAPE_PROXYTYPE) r=static_cast<const btSphereShape*>(shape)->getRadius();
    else return;
    constexpr int side=16;
    V prev[side],row[side];
    for(int j=0;j<10;++j){
        float phi=-pi*.5f+(j<=4?j:j-1)*(pi/8.f);
        for(int i=0;i<side;++i){
            float t=i*2*pi/side;
            row[i]=V(r*std::cos(phi)*std::cos(t),r*std::sin(phi)+(j<=4?-h:h),r*std::cos(phi)*std::sin(t));
        }
        if(j) for(int i=0;i<side;++i){
            int k=(i+1)%side;
            paint(prev[i],prev[k],row[i]);paint(prev[k],row[k],row[i]);
        }
        std::copy(std::begin(row),std::end(row),std::begin(prev));
    }
}

int wmain(int argc,wchar_t** argv) try {
    const bool probe=argc==11 && std::wstring(argv[10])==L"probe";
    if(!probe && argc!=13) throw std::runtime_error("model motion raw.rgb startFrame sourceFrames gravity showLegs leftBone rightBone [probe | centerX centerY scale]");
    int start=std::stoi(argv[4]), length=std::stoi(argv[5]);
    if(start<0 || length<2 || length>600) throw std::runtime_error("Invalid clip interval");
    auto source=saba::ToUtf8String(argv[1]);
    auto model=std::make_shared<saba::PMXModel>();
    saba::PMXFile pmx;
    if(!model->Load(source,"") || !saba::ReadPMXFile(&pmx,source.c_str()) || !model->GetVertexCount()) throw std::runtime_error("Cannot load skirt mesh");
    model->SetParallelUpdateHint(1);
    saba::VMDAnimation animation;
    saba::VMDFile motion;
    if(!animation.Create(model) || !saba::ReadVMDFile(&motion,saba::ToUtf8String(argv[2]).c_str()) || !animation.Add(motion)) throw std::runtime_error("Cannot load VMD");
    // Controlled drives should visibly translate in the frame. External dances
    // may traverse a whole stage and are still framed around the moving pelvis.
    const bool fixedWorldCamera = motion.m_header.m_modelName.ToString() == "SkirtPickerDrive";
    int last=0,matched=0;
    for(const auto& k:motion.m_motions){
        last=std::max(last,int(k.m_frame));
        if(model->GetNodeManager()->GetMMDNode(k.m_boneName.ToUtf8String())) ++matched;
    }
    if(start>=last) throw std::runtime_error("Clip starts after the last motion key");
    auto aliases=aliasControllers(*model,motion,std::stoi(argv[8]),std::stoi(argv[9]));
    if(!matched && aliases.empty()) throw std::runtime_error("No matching motion controls");
    auto physics=model->GetMMDPhysics();
    auto world=physics->GetDynamicsWorld();
    world->setGravity(btVector3(0,-std::stof(argv[6]),0));
    physics->SetFPS(60);physics->SetMaxSubStepCount(1);
    world->setLatencyMotionStateInterpolation(false);
    for(int i=0;i<world->getNumCollisionObjects();++i){
        auto b=world->getCollisionObjectArray()[i];
        if(b->getCollisionShape()->getShapeType()==STATIC_PLANE_PROXYTYPE){
            auto t=b->getWorldTransform();t.setOrigin(btVector3(0,-10000,0));
            b->setWorldTransform(t);world->updateSingleAabb(b);
        }
    }
    model->InitializeAnimation();
    auto triangles=faces(*model);
    auto rest=model->GetPositions();
    V low=rest[0],high=rest[0];
    for(size_t i=1;i<model->GetVertexCount();++i){low=glm::min(low,rest[i]);high=glm::max(high,rest[i]);}
    V restCenter=(high+low)*.5f,span=high-low;
    Camera cam;
    cam.eye=glm::normalize(V(.36f,.09f,1));cam.right=glm::normalize(glm::cross(V(0,1,0),cam.eye));cam.up=glm::cross(cam.eye,cam.right);
    cam.scale=probe?1.f:std::stof(argv[12]);
    V offset=probe?V(0):cam.right*std::stof(argv[10])+cam.up*std::stof(argv[11]);
    auto nm=model->GetNodeManager();
    saba::MMDNode* follow=nullptr;
    for(auto n:{"下半身","Hips","hips","センター","Center","Root"}) if(!follow)follow=nm->GetMMDNode(n);
    if(!follow && nm->GetNodeCount()) follow=nm->GetMMDNode(size_t(0));
    auto origin=[&](){return follow?V(follow->GetGlobalTransform()[3]):V(0);};
    V restFollow=origin();
    std::vector<unsigned> legs;
    for(unsigned i=0;i<pmx.m_rigidbodies.size();++i){
        auto& b=pmx.m_rigidbodies[i];
        auto lastColon=b.m_name.rfind(':');
        if(std::stoi(argv[7]) && b.m_name.rfind("SP:",0)==0 && lastColon!=std::string::npos
            && b.m_name.compare(lastColon+1,3,"Leg")==0) legs.push_back(i);
    }
    auto update=[&](float f,bool reset){
        model->BeginAnimation();animation.Evaluate(f);
        for(auto& it:aliases)it.second.Evaluate(f);
        model->UpdateMorphAnimation();model->UpdateNodeAnimation(false);
        if(reset)model->ResetPhysics();
        model->UpdatePhysicsAnimation(1.f/60);
        model->UpdateNodeAnimation(true);model->EndAnimation();
    };
    // Initialize the bodies in the incoming pose. Run the preceding motion up
    // to the cut so a clip taken halfway through a dance has physical history.
    float before=std::max(0,start-20);
    update(before,true);
    for(int i=0;i<25;++i) update(before,false);
    for(float t=before+.5f;t<start;t+=.5f) update(t,false);
    std::ofstream out;
    if(!probe){
        out.open(std::filesystem::path(argv[3]),std::ios::binary);
        if(!out) throw std::runtime_error("Cannot write preview frames");
    }
    Canvas canvas,legLayer;
    ViewBounds bounds;
    std::vector<V> projected(model->GetVertexCount());
    // Equal weight per selected skinned vertex. Use the lower 35% by rest
    // height, and remove the supporting bone's translation AND rotation.
    std::vector<size_t> hem;
    const float hemCutoff = low.y + .35f*span.y;
    for(size_t i=0;i<model->GetVertexCount();++i)
        if(rest[i].y<=hemCutoff) hem.push_back(i);
    std::vector<V> initial(hem.size()),previous(hem.size());
    double peak=0, speedSum=0;
    int speedFrames=0;
    for(int tick=0;tick<length*2;++tick){
        update(std::min(float(last),start+tick*.5f),false);
        if(tick%3)continue;
        model->Update();
        const auto p=model->GetUpdatePositions();
        cam.center=fixedWorldCamera ? restCenter : restCenter+origin()-restFollow;
        if(probe){
            for(size_t i=0;i<projected.size();++i) bounds.include(cam,p[i]);
            for(unsigned i:legs) drawLeg(legLayer,cam,*model->GetPhysicsManager()->GetRigidBodys()->at(i),&bounds);
            if(tick%18==0){
                auto inverse=follow?glm::inverse(follow->GetGlobalTransform()):glm::mat4(1);
                writeContourSample(p,projected.size(),rest,hemCutoff,inverse,cam);
            }
            continue;
        }
        cam.center+=offset;
        auto inverse=follow?glm::inverse(follow->GetGlobalTransform()):glm::mat4(1);
        double displacement2=0,speed2=0;
        for(size_t j=0;j<hem.size();++j){
            V relative=V(inverse*glm::vec4(p[hem[j]],1));
            if(!tick) initial[j]=previous[j]=relative;
            auto d=relative-initial[j],velocity=(relative-previous[j])*float(fps);
            displacement2+=glm::dot(d,d);speed2+=glm::dot(velocity,velocity);
            previous[j]=relative;
        }
        peak=std::max(peak,std::sqrt(displacement2/hem.size()));
        if(tick>=length*2-30){speedSum+=speed2/hem.size();++speedFrames;}
        canvas.clear();
        for(size_t i=0;i<projected.size();++i) projected[i]=cam.project(p[i]);
        for(auto& tri:triangles){
            auto a=tri[0],b=tri[1],c=tri[2];
            float y=(rest[a].y+rest[b].y+rest[c].y)/3;
            float band=std::clamp((y-low.y)/std::max(.001f,span.y),0.f,1.f);
            V color=glm::mix(V(47,106,117),V(124,184,181),band);
            canvas.triangle(projected[a],projected[b],projected[c],color*shade(p[a],p[b],p[c],cam.eye));
        }
        if(!legs.empty()){
            legLayer.clear();
            for(unsigned i:legs) drawLeg(legLayer,cam,*model->GetPhysicsManager()->GetRigidBodys()->at(i));
            for(size_t i=0;i<canvas.depths.size();++i){
                if(legLayer.depths[i]<=canvas.depths[i]) continue;
                for(int k=0;k<3;++k){
                    size_t c=3*i+k;
                    canvas.rgb[c]=static_cast<unsigned char>(.74f*legLayer.rgb[c]+.26f*canvas.rgb[c]);
                }
            }
        }
        out.write(reinterpret_cast<const char*>(canvas.rgb.data()),canvas.rgb.size());
    }
    if(probe){
        std::cout<<std::setprecision(9)<<"low_x="<<bounds.low.x<<" high_x="<<bounds.high.x
                 <<" low_y="<<bounds.low.y<<" high_y="<<bounds.high.y<<"\n";
        return 0;
    }
    if(!out) throw std::runtime_error("Frame write failed");
    std::cout<<"matched_keys="<<matched<<" aliases="<<aliases.size()<<" triangles="<<triangles.size()<<" leg_shapes="<<legs.size()
             <<" hem_samples="<<hem.size()<<" hem_peak_rms="<<peak
             <<" last_half_second_speed_rms="<<std::sqrt(speedSum/std::max(speedFrames,1))<<"\n";
    return 0;
} catch(const std::exception& ex){std::cerr<<ex.what()<<"\n";return 1;}
