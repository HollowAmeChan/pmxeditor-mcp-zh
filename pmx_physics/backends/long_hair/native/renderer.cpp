#include "../../skirt/native/renderer_common.hpp"
#include <cstdio>
#include <numeric>
#include <set>
#include <sstream>

// Vertex membership follows the strongest combined skin influence on a selected
// strand. The depth coordinate is the weighted average longitudinal bone index.
struct Strand {
    std::map<int,int> bones;
    std::vector<std::pair<float,size_t>> vertices;
    std::array<std::vector<size_t>,3> sections;
    saba::MMDNode* end = nullptr;
    V color;
    bool left = false, surfaceTip = false;
    V tipOffset{0};
    std::array<saba::MMDNode*,3> sampleBones{};
    V worldBoneTip() const {return V(end->GetGlobalTransform()*glm::vec4(tipOffset,1));}
    double peak = 0, angle = 0, finalSpeed = 0;
    glm::quat initialRotation;
    std::vector<V> initial, previous;
};

using Strands = std::map<int,Strand>;
auto memberships(const saba::PMXVertex& v) {
    using W = saba::PMXVertexWeight;
    std::map<int,float> result;
    switch(v.m_weightType) {
    case W::BDEF1: result[v.m_boneIndices[0]] = 1; break;
    case W::BDEF2: case W::SDEF:
        result[v.m_boneIndices[0]] += v.m_boneWeights[0];
        result[v.m_boneIndices[1]] += 1-v.m_boneWeights[0];
        break;
    default:
        for(int i=0;i<4;++i) result[v.m_boneIndices[i]] += v.m_boneWeights[i];
    }
    return result;
}

Strands findStrands(const saba::PMXFile& file,saba::PMXModel& model,std::vector<int>& owner,
                    const std::filesystem::path& manifest) {
    Strands strands;
#ifdef SPARSE_HAIR
    // Measure every skinned FK bone, including those between physical pivots.
    std::ifstream input(manifest);
    if(!input) throw std::runtime_error("Cannot read original hair chains");
    std::set<int> used;
    std::string line;
    while(std::getline(input,line)) {
        std::istringstream row(line);
        int chain=int(strands.size()), index=0, bone;
        while(row>>bone) {
            if(bone<0 || size_t(bone)>=file.m_bones.size() || !used.insert(bone).second)
                throw std::runtime_error("Invalid or repeated original strand bone");
            strands[chain].bones[index++]=bone;
        }
        if(!row.eof() || !index) throw std::runtime_error("Malformed original hair chain");
    }
#else
    for (auto& body : file.m_rigidbodies) {
        auto tag=body.m_name.rfind(":Strand");
        if(body.m_name.rfind("LH:",0)!=0 || tag==std::string::npos) continue;
        int chain,depth;
        if(std::sscanf(body.m_name.c_str()+tag,":Strand%d.%d",&chain,&depth)==2 && body.m_boneIndex>=0)
            strands[chain].bones[depth]=body.m_boneIndex;
    }
#endif
    if(strands.empty()) throw std::runtime_error("Candidate contains no fitted long-hair strands");
    std::map<int,std::pair<int,float>> lookup;
    for(auto& entry:strands) {
        int chain=entry.first; auto& strand=entry.second;
        float arc=0; int previous=-1;
        for(auto [depth,bone]:strand.bones) {
            if(previous>=0) arc+=glm::distance(file.m_bones[bone].m_position,file.m_bones[previous].m_position);
            lookup[bone]={chain,arc}; previous=bone;
        }
        for(auto [depth,bone]:strand.bones) lookup[bone].second/=std::max(.00001f,arc);
        int end=strand.bones.rbegin()->second;
        strand.end=model.GetNodeManager()->GetMMDNode(size_t(end));
        const auto& tip=file.m_bones[end];
        V offset=tip.m_positionOffset;
        if((uint16_t(tip.m_boneFlag)&1)!=0) {
            if(tip.m_linkBoneIndex>=0) offset=file.m_bones[tip.m_linkBoneIndex].m_position-tip.m_position;
            else offset=V(0);
        }
        if(glm::length(offset)<1e-6f && strand.bones.size()>1)
            offset=tip.m_position-file.m_bones[std::next(strand.bones.rbegin())->second].m_position;
        strand.tipOffset=V(offset.x,offset.y,-offset.z); // PMX to Saba's coordinates
        for(int band=0;band<3;++band) {
            float target=std::array<float,3>{.12f,.53f,.95f}[band];
            auto nearest=std::min_element(strand.bones.begin(),strand.bones.end(),[&](auto& a,auto& b) {
                return std::abs(lookup[a.second].second-target)<std::abs(lookup[b.second].second-target);
            });
            strand.sampleBones[band]=model.GetNodeManager()->GetMMDNode(size_t(nearest->second));
        }
    }
    for(size_t i=0;i<file.m_vertices.size();++i) {
        std::map<int,std::pair<float,float>> influence;
        for(auto [bone,w]:memberships(file.m_vertices[i])) {
            if(w<=0 || !lookup.count(bone)) continue;
            auto [chain,depth]=lookup.at(bone);
            influence[chain].first+=w;
            influence[chain].second+=w*depth;
        }
        if(influence.empty()) continue;
        auto winner=std::max_element(influence.begin(),influence.end(),[](auto& a,auto& b){return a.second.first < b.second.first;});
        if(winner->second.first<.15f) continue;
        owner[i]=winner->first;
        strands.at(winner->first).vertices.emplace_back(winner->second.second / winner->second.first,i);
    }
    for(auto& entry:strands) {
        auto& strand=entry.second;
        auto& verts=strand.vertices;
        // A helper rail with weights only at the root is not a visible hair tip.
        // Such rails only contribute bone diagnostics when visible strands exist.
        strand.surfaceTip=std::count_if(verts.begin(),verts.end(),[](auto v){return v.first>=.75f;})>=3;
        if(strand.surfaceTip) for(int band=0;band<3;++band) {
            float target=std::array<float,3>{.12f,.53f,.95f}[band];
            float smallest=std::numeric_limits<float>::max();
            for(auto [d,i]:verts) smallest=std::min(smallest,std::abs(d-target));
            for(auto [d,i]:verts) if(std::abs(d-target)<=std::max(.075f,smallest+.00001f))
                strand.sections[band].push_back(i);
        }
        auto size=strand.surfaceTip?strand.sections[2].size():1;
        strand.initial.resize(size); strand.previous.resize(size);
    }
    return strands;
}

saba::MMDNode* headReference(saba::PMXModel& model,const saba::PMXFile& pmx,const Strands& strands) {
    for(size_t i=0;i<pmx.m_bones.size();++i) {
        const auto& b=pmx.m_bones[i];
        if(b.m_name=="頭" || b.m_name=="Head" || b.m_englishName=="Head" || b.m_englishName=="head")
            return model.GetNodeManager()->GetMMDNode(i);
    }
    // For non-humanoids use the nearest common ancestor of the strand roots.
    auto node=[&](int i){return model.GetNodeManager()->GetMMDNode(size_t(i));};
    auto common=node(strands.begin()->second.bones.begin()->second)->GetParent();
    for(const auto& entry:strands) {
        auto parent=node(entry.second.bones.begin()->second)->GetParent();
        while(common) {
            auto n=parent;
            while(n && n!=common) n=n->GetParent();
            if(n) break;
            common=common->GetParent();
        }
    }
    if(!common) throw std::runtime_error("No head or shared hair support bone");
    return common;
}

// A small neutral head with a nose marks the animated root and its facing.
// It is only drawn for orientation and has no collision or signature weight.
struct HeadMarker {
    std::vector<V> points;
    std::vector<Face> triangles;
    explicit HeadMarker(float radius,V center) {
        constexpr unsigned rings=10,slices=16;
        for(unsigned y=0;y<=rings;++y) for(unsigned x=0;x<slices;++x) {
            float a=pi*(float(y)/rings-.5f),b=2*pi*x/slices;
            points.push_back(center+radius*V(.88f*std::cos(a)*std::sin(b),1.12f*std::sin(a),.80f*std::cos(a)*std::cos(b)));
            if(!y) continue;
            auto row=y*slices,previous=row-slices,other=(x+1)%slices;
            triangles.push_back({row+x,previous+x,previous+other});
            triangles.push_back({row+x,previous+other,row+other});
        }
        unsigned n=unsigned(points.size());
        for(V v:{V(-.11,-.08,.76),V(.11,-.08,.76),V(0,.14,.77),V(0,-.04,1.02)}) points.push_back(center+v*radius);
        for(Face f: {Face{n,n+1,n+3},Face{n,n+3,n+2},Face{n+2,n+3,n+1}}) triangles.push_back(f);
    }
    void draw(const glm::mat4& transform,const Camera& camera,Canvas& canvas,ViewBounds* bounds) const {
        std::vector<V> world;
        for(auto p:points) {
            V v=V(transform*glm::vec4(p,1));
            if(bounds) bounds->include(camera,v);
            else world.push_back(v);
        }
        if(!bounds) for(auto [a,b,c]:triangles)
            canvas.triangle(camera.project(world[a]),camera.project(world[b]),camera.project(world[c]),
                            V(206,198,191)*shade(world[a],world[b],world[c],camera.eye));
    }
};

int wmain(int argc,wchar_t** argv) try {
    bool probe=argc==11 && std::wstring(argv[10])==L"probe";
    if(!probe && argc!=13) throw std::runtime_error("model motion raw start length gravity reserved left right [probe | x y scale]");
    int start=std::stoi(argv[4]), length=std::stoi(argv[5]);
    if(start<0 || length<2 || length>600) throw std::runtime_error("Invalid clip interval");
    auto source=saba::ToUtf8String(argv[1]);
    auto model=std::make_shared<saba::PMXModel>(); saba::PMXFile pmx;
    if(!model->Load(source,"") || !saba::ReadPMXFile(&pmx,source.c_str()) || !model->GetVertexCount()) throw std::runtime_error("Cannot load skinned hair mesh");
    model->SetParallelUpdateHint(1);
    saba::VMDAnimation animation; saba::VMDFile motion;
    if(!animation.Create(model) || !saba::ReadVMDFile(&motion,saba::ToUtf8String(argv[2]).c_str()) || !animation.Add(motion))
        throw std::runtime_error("Cannot load VMD");
    auto aliases=aliasControllers(*model,motion,std::stoi(argv[8]),std::stoi(argv[9]));
    int last=0,matched=0;
    for(const auto& k:motion.m_motions) {
        last=std::max(last,int(k.m_frame));
        if(model->GetNodeManager()->GetMMDNode(k.m_boneName.ToUtf8String())) ++matched;
    }
    if(start>=last || (!matched && aliases.empty())) throw std::runtime_error("Motion interval has no matching controls");
    auto physics=model->GetMMDPhysics(); auto world=physics->GetDynamicsWorld();
    world->setGravity(btVector3(0,-std::stof(argv[6]),0));
    physics->SetFPS(60);physics->SetMaxSubStepCount(1);world->setLatencyMotionStateInterpolation(false);
    for(int i=0;i<world->getNumCollisionObjects();++i) {
        auto body=world->getCollisionObjectArray()[i];
        if(body->getCollisionShape()->getShapeType()==STATIC_PLANE_PROXYTYPE) {
            auto t=body->getWorldTransform();t.setOrigin(btVector3(0,-10000,0));
            body->setWorldTransform(t);world->updateSingleAabb(body);
        }
    }
    model->InitializeAnimation();
    auto triangles=faces(*model);
    std::vector<int> owners(model->GetVertexCount(),-1);
    auto strands=findStrands(pmx,*model,owners,std::filesystem::path(argv[3]).parent_path()/"strand-bones.txt");
    const bool useSurface=std::any_of(strands.begin(),strands.end(),[](auto& pair){return pair.second.surfaceTip;});
    auto head=headReference(*model,pmx,strands);
    auto restHead=head->GetGlobalTransform(), inverseRestHead=glm::inverse(restHead);
    V rootCenter(0); float radius=0;
    size_t mounts=strands.size();
#ifdef CARD_BALANCE
    int mainCount=std::stoi(argv[7]);
    if(mainCount<=0 || size_t(mainCount)>=strands.size()) throw std::runtime_error("Expected both main and fine strands");
    mounts=size_t(mainCount);
#endif
    for(auto& entry:strands) {
        auto& s=entry.second;
        auto node=model->GetNodeManager()->GetMMDNode(size_t(s.bones.begin()->second));
        auto root=V(inverseRestHead * node->GetGlobalTransform()[3]);
        s.left=root.x>=0;
        s.color=s.left?V(94,110,180):V(66,148,144);
#ifdef CARD_BALANCE
        // The manifest lists the complete main strands first and fine cards last.
        s.color=entry.first<mainCount ? V(122,148,157) : V(239,105,39);
        if(entry.first>=mainCount) continue;
#endif
        rootCenter+=root;
        radius=std::max(radius,glm::length(glm::vec2(root.x,root.z)));
    }
    rootCenter/=float(mounts);
    auto rest=model->GetPositions(); V low=rest[0],high=rest[0];
    for(size_t i=1;i<owners.size();++i) {low=glm::min(low,rest[i]);high=glm::max(high,rest[i]);}
    radius=std::max(radius*.86f,(high.y-low.y)*.065f);
    HeadMarker marker(std::max(radius,.01f),V(0,rootCenter.y+.22f*radius,0));
    auto update=[&](float frame,bool reset) {
        model->BeginAnimation();animation.Evaluate(frame);
        for(auto& pair:aliases) pair.second.Evaluate(frame);
        model->UpdateMorphAnimation();model->UpdateNodeAnimation(false);
        if(reset) model->ResetPhysics();
        model->UpdatePhysicsAnimation(1.f/60);model->UpdateNodeAnimation(true);model->EndAnimation();
    };
    float before=std::max(0,start-20); update(before,true);
    for(int i=0;i<25;++i) update(before,false);
    for(float t=before+.5f;t<start;t+=.5f) update(t,false);
    Camera cam;
    cam.eye=glm::normalize(V(.29f,.08f,1));cam.right=glm::normalize(glm::cross(V(0,1,0),cam.eye));cam.up=glm::cross(cam.eye,cam.right);
    cam.scale=probe?1.f:std::stof(argv[12]);
    V offset=probe?V(0):cam.right*std::stof(argv[10])+cam.up*std::stof(argv[11]);
    bool stageCamera=motion.m_header.m_modelName.ToString()=="SkirtPickerDrive";
    std::ofstream out;
    if(!probe) {out.open(std::filesystem::path(argv[3]),std::ios::binary);if(!out) throw std::runtime_error("Cannot write raw video");}
    ViewBounds bounds; Canvas canvas; std::vector<V> projected(owners.size());
    std::vector<V> colors;
    for(auto [a,b,c]:triangles) {
        int n=owners[a]>=0?owners[a]:owners[b]>=0?owners[b]:owners[c];
        if(n>=0) colors.push_back(strands.at(n).color);
        else colors.push_back(rest[a].x>=restHead[3].x?V(94,110,180):V(66,148,144));
    }
    int tailFrames=0;
    double headTravel=0,headAngle=0;
    glm::mat4 initialHead(1);
    for(int tick=0;tick<length*2;++tick) {
        update(std::min(float(last),start+.5f*tick),false);
        if(tick%3) continue;
        model->Update(); auto positions=model->GetUpdatePositions();
        auto transform=head->GetGlobalTransform(), inverse=glm::inverse(transform);
        if(!tick) initialHead=transform;
        headTravel=std::max(headTravel,double(glm::length(V(transform[3]-initialHead[3]))));
        headAngle=std::max(headAngle,double(glm::degrees(2.f*std::acos(std::clamp(std::abs(glm::dot(glm::quat_cast(initialHead),glm::quat_cast(transform))),0.f,1.f)))));
        cam.center=(low+high)*.5f+offset;
        if(!stageCamera) cam.center+=V(transform[3]-restHead[3]);
        if(probe) {
            for(size_t i=0;i<owners.size();++i) bounds.include(cam,positions[i]);
            marker.draw(transform,cam,canvas,&bounds);
            if(tick%18==0) {
                std::cout<<std::setprecision(9)<<"signature_sample=";
                bool first=true;
                for(auto& entry:strands) {
                    auto& s=entry.second;
                    if(useSurface && !s.surfaceTip) continue;
                    for(int band=0;band<3;++band) {
                        auto& section=s.sections[band];
                        V mean(0);
                        if(s.surfaceTip) {
                            for(size_t i:section) mean+=positions[i];
                            mean/=float(section.size());
                        } else {
                            mean=band==2?s.worldBoneTip():V(s.sampleBones[band]->GetGlobalTransform()[3]);
                        }
                        mean=V(inverse*glm::vec4(mean,1));
                        if(!first) std::cout<<',';
                        std::cout<<mean.x<<','<<mean.y<<','<<mean.z;
                        first=false;
                    }
                }
                std::cout<<'\n';
            }
            continue;
        }
        bool late=tick>=length*2-30;
        if(late) ++tailFrames;
        for(auto& entry:strands) {
            auto& s=entry.second;auto& tip=s.sections.back();
            double displacement=0,speed=0;
            for(size_t j=0;j<s.initial.size();++j) {
                V world=s.surfaceTip?positions[tip[j]]:s.worldBoneTip();
                V current=V(inverse*glm::vec4(world,1));
                if(!tick) s.initial[j]=s.previous[j]=current;
                V delta=current-s.initial[j],v=float(fps)*(current-s.previous[j]);
                displacement+=glm::dot(delta,delta);speed+=glm::dot(v,v);s.previous[j]=current;
            }
            s.peak=std::max(s.peak,std::sqrt(displacement/s.initial.size()));
            if(late) s.finalSpeed+=speed/s.initial.size();
            auto q=glm::normalize(glm::quat_cast(inverse*s.end->GetGlobalTransform()));
            if(!tick) s.initialRotation=q;
            double cosine=std::clamp<double>(std::abs(glm::dot(q,s.initialRotation)),0.,1.);
            s.angle=std::max(s.angle,2*std::acos(cosine)*180/pi);
        }
        canvas.clear();
        for(size_t i=0;i<owners.size();++i) projected[i]=cam.project(positions[i]);
        marker.draw(transform,cam,canvas,nullptr);
        for(size_t i=0;i<triangles.size();++i) {
            auto [a,b,c]=triangles[i];
            canvas.triangle(projected[a],projected[b],projected[c],colors[i]*shade(positions[a],positions[b],positions[c],cam.eye));
        }
        out.write(reinterpret_cast<const char*>(canvas.rgb.data()),canvas.rgb.size());
    }
    if(probe) {
        std::cout<<std::setprecision(9)<<"low_x="<<bounds.low.x<<" high_x="<<bounds.high.x<<" low_y="<<bounds.low.y<<" high_y="<<bounds.high.y<<"\n";
    } else {
        if(!out) throw std::runtime_error("Frame write failed");
        std::cout<<"triangles="<<triangles.size()<<" strands="<<strands.size()<<" matched_keys="<<matched
                 <<" head_travel="<<headTravel<<" head_rotation_deg="<<headAngle;
        for(bool left:{true,false}) {
            int surfaceCount=0,boneCount=0; double peak=0,angle=0,speed=0,bonePeak=0,boneAngle=0,boneSpeed=0;
            for(auto& entry:strands) if(entry.second.left==left) {
                auto& s=entry.second;
                if(s.surfaceTip) {
                    ++surfaceCount;peak=std::max(peak,s.peak);angle=std::max(angle,s.angle);speed+=s.finalSpeed;
                } else {
                    ++boneCount;bonePeak=std::max(bonePeak,s.peak);boneAngle=std::max(boneAngle,s.angle);boneSpeed+=s.finalSpeed;
                }
            }
            if(!surfaceCount && !boneCount) continue;
            auto side=left?" left_":" right_";
            std::cout<<side<<"strands="<<surfaceCount+boneCount<<side<<"surface_tips="<<surfaceCount<<side<<"bone_tips="<<boneCount;
            if(surfaceCount) std::cout<<side<<"tip_peak_rms="<<peak<<side<<"tip_rotation_deg="<<angle
                                      <<side<<"last_half_second_speed_rms="<<std::sqrt(speed/(surfaceCount*std::max(tailFrames,1)));
            if(boneCount) std::cout<<side<<"bone_tip_peak="<<bonePeak<<side<<"bone_tip_rotation_deg="<<boneAngle
                                   <<side<<"bone_last_half_second_speed_rms="<<std::sqrt(boneSpeed/(boneCount*std::max(tailFrames,1)));
        }
        std::cout<<"\n";
    }
    return 0;
} catch(const std::exception& ex) {std::cerr<<ex.what()<<"\n";return 1;}
